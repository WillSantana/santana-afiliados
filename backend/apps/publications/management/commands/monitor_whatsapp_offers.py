import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.publications.affiliate_watcher import (
    AffiliateAutomationError,
    acquire_process_lock,
    close_automation_tab,
    current_publish_window_status,
    daily_publication_count,
    disconnect_automation_browser,
    discover_all_whatsapp_groups,
    open_automation_browser,
    parse_publish_windows,
    process_offer,
    prune_old_offer_records,
    mark_stale_processing_as_uncertain,
    read_group_offers,
    record_new_offers,
    record_startup_baseline,
    release_process_lock,
    reset_overflow_pending_queue,
    select_next_pending_offer,
    wait_for_publish_window,
)
from apps.publications.group_config import (
    get_destination_groups,
    get_source_group_names,
    get_whatsapp_groups,
)
from apps.publications.models import IncomingAffiliateOffer, IncomingOfferStatus

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Monitora grupos WhatsApp e republica ofertas meli.la automaticamente.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--send',
            action='store_true',
            help='Ativa o envio automático pelo WhatsApp Web. Sem esta opção, apenas registra novos links.',
        )
        parser.add_argument(
            '--once',
            action='store_true',
            help='Faz uma leitura, processa no máximo uma oferta e encerra.',
        )
        parser.add_argument(
            '--prepare-only',
            action='store_true',
            help='Prepara uma oferta pendente e valida o afiliado, sem enviar ao WhatsApp.',
        )
        parser.add_argument(
            '--source-group',
            help='Limita esta execução a uma origem configurada pelo nome exato.',
        )
        parser.add_argument(
            '--retry-failed',
            action='store_true',
            help='Recoloca na fila falhas ocorridas antes de tentar enviar.',
        )
        parser.add_argument(
            '--process-existing',
            action='store_true',
            help='Não ignora os links já visíveis no grupo durante a inicialização.',
        )
        parser.add_argument(
            '--reprocess-ignored',
            action='store_true',
            help='Coloca na fila para processamento as ofertas que foram registradas como ignoradas/histórico.',
        )
        parser.add_argument(
            '--all-groups',
            action='store_true',
            help=(
                'Descobre automaticamente todos os grupos visíveis no WhatsApp Web '
                'e os monitora como origem. As ofertas são reenviadas para todos os '
                'grupos destino configurados (ou para todos os grupos, se --send-all-groups '
                'também for usado).'
            ),
        )
        parser.add_argument(
            '--send-all-groups',
            action='store_true',
            help=(
                'Combinado com --all-groups: republica as ofertas em TODOS os grupos '
                'descobertos (exceto o grupo de origem da oferta). Requer --send.'
            ),
        )
        parser.add_argument(
            '--channel-mode',
            choices=['all', 'vip-only', 'open-only'],
            default='all',
            help=(
                'Blindagem de Escala (Fase 3): limita os envios a "vip-only" (chip exclusivo VIP), '
                '"open-only" (chip separado de grupos abertos) ou "all" (padrão).'
            ),
        )
        parser.add_argument(
            '--chrome-address',
            type=str,
            default='',
            help='Sobrescreve AFFILIATE_BOT_CHROME_DEBUGGER_ADDRESS nesta execução (ex.: 127.0.0.1:9223).',
        )

    def handle(self, *args, **options):
        all_groups_mode = options.get('all_groups', False)
        send_all_groups_mode = options.get('send_all_groups', False)
        channel_mode = options.get('channel_mode', 'all') or 'all'
        chrome_address_override = (options.get('chrome_address') or '').strip()
        if chrome_address_override:
            settings.AFFILIATE_BOT_CHROME_DEBUGGER_ADDRESS = chrome_address_override
            self.stdout.write(
                self.style.NOTICE(f'Chrome dedicado sobrescrito para: {chrome_address_override}')
            )
        if channel_mode != 'all':
            self.stdout.write(
                self.style.NOTICE(f'Modo de canal ativo (Blindagem de Escala): {channel_mode}')
            )

        groups = get_whatsapp_groups()
        source_groups = get_source_group_names(groups)
        if options['source_group']:
            if options['source_group'] not in source_groups:
                raise CommandError(
                    f'A origem “{options["source_group"]}” não está configurada.'
                )
            source_groups = [options['source_group']]
        target_groups = [
            group['name'] for group in get_destination_groups(groups, channel_mode=channel_mode)
        ]
        daily_limit = getattr(settings, 'AFFILIATE_BOT_DAILY_LIMIT', 20)
        poll_interval = getattr(settings, 'AFFILIATE_BOT_POLL_INTERVAL_SECONDS', 10)

        if not all_groups_mode:
            if not source_groups:
                raise CommandError('Cadastre ao menos um grupo de origem na configuração do WhatsApp.')
            if options['send'] and not target_groups:
                raise CommandError('Cadastre ao menos um grupo de destino antes de ativar o envio.')
        if options['prepare_only'] and options['send']:
            raise CommandError('--prepare-only não pode ser usado junto com --send.')
        if options['prepare_only'] and not options['once']:
            raise CommandError('--prepare-only exige --once para limitar a operação a uma oferta.')
        if not 1 <= daily_limit <= 500:
            raise CommandError('AFFILIATE_BOT_DAILY_LIMIT deve estar entre 1 e 500.')
        if poll_interval < 3:
            raise CommandError('AFFILIATE_BOT_POLL_INTERVAL_SECONDS deve ser no mínimo 3.')

        lock_file = None
        browser = None
        try:
            lock_file = acquire_process_lock()
            if options['retry_failed']:
                retry_filter = {} if all_groups_mode else {'source_group__in': source_groups}
                retried = IncomingAffiliateOffer.objects.filter(
                    **retry_filter,
                    status=IncomingOfferStatus.FAILED
                ).update(
                    status=IncomingOfferStatus.PENDING,
                    error_message='',
                    processed_at=None,
                    updated_at=timezone.now(),
                )
                self.stdout.write(f'{retried} oferta(s) retornaram à fila.')

            if options.get('reprocess_ignored'):
                ignored_filter = {} if all_groups_mode else {'source_group__in': source_groups}
                reprocessed = IncomingAffiliateOffer.objects.filter(
                    **ignored_filter,
                    status=IncomingOfferStatus.IGNORED
                ).update(
                    status=IncomingOfferStatus.PENDING,
                    error_message='',
                    processed_at=None,
                    updated_at=timezone.now(),
                )
                self.stdout.write(
                    self.style.SUCCESS(
                        f'{reprocessed} oferta(s) anteriormente ignoradas foram recolocadas na fila de processamento.'
                    )
                )

            pruned = prune_old_offer_records()
            if pruned:
                self.stdout.write(f'{pruned} registro(s) terminal(is) antigos foram removidos.')
            uncertain = mark_stale_processing_as_uncertain()
            if uncertain:
                self.stdout.write(
                    self.style.WARNING(
                        f'{uncertain} oferta(s) interrompida(s) anteriormente foram marcadas '
                        'como incertas e não serão reenviadas.'
                    )
                )

            browser = open_automation_browser()
            whatsapp_tab = browser.current_window_handle
            close_automation_tab(browser, fallback_tab=whatsapp_tab)

            # --- Modo --all-groups: descobrir todos os grupos do WhatsApp Web ---
            if all_groups_mode:
                self.stdout.write('Descobrindo todos os grupos do WhatsApp Web (pode levar ~20s)...')
                discovered = discover_all_whatsapp_groups(browser)
                if not discovered:
                    raise CommandError(
                        'Não foi possível descobrir grupos. Certifique-se de estar logado no WhatsApp Web.'
                    )
                source_groups = discovered
                if send_all_groups_mode:
                    target_groups = list(discovered)
                    self.stdout.write(
                        self.style.SUCCESS(
                            f'{len(discovered)} grupo(s) descobertos — cada oferta será reenviada para todos os outros grupos.'
                        )
                    )
                else:
                    self.stdout.write(
                        self.style.SUCCESS(
                            f'{len(discovered)} grupo(s) descobertos como origem. '
                            f'Destinos: {", ".join(target_groups) if target_groups else "nenhum configurado"}.'
                        )
                    )
            # -----------------------------------------------------------------

            seen_links_by_group = {}
            for source_group in source_groups:
                try:
                    initial_offers = read_group_offers(browser, source_group)
                except Exception as exc:
                    self.stdout.write(
                        self.style.WARNING(f'Aviso ao ler "{source_group}": {exc}. Pulando.')
                    )
                    seen_links_by_group[source_group] = set()
                    continue
                if not options.get('process_existing'):
                    record_startup_baseline(initial_offers, source_group)
                    seen_links_by_group[source_group] = set(initial_offers)
                else:
                    new_baseline = record_new_offers(initial_offers, source_group)
                    seen_links_by_group[source_group] = set(initial_offers)
                    self.stdout.write(
                        self.style.SUCCESS(
                            f'{len(new_baseline)} oferta(s) existentes em "{source_group}" colocadas na fila para processamento.'
                        )
                    )
            self.stdout.write(
                self.style.SUCCESS(
                    f'Monitorando {len(source_groups)} origem(ns): '
                    f'{", ".join(source_groups)} → '
                    f'{", ".join(target_groups) if target_groups else "nenhum destino cadastrado"}; '
                    f'teto diário: {daily_limit}.'
                )
            )
            affiliate_tab = None
            publish_windows = parse_publish_windows()
            if options['send']:
                self.stdout.write('Envio automático ativado via WhatsApp Web/Selenium.')
                if publish_windows:
                    summary = ', '.join(
                        f'{h:02d}:{m:02d} ({lim})' for h, m, lim in publish_windows
                    )
                    self.stdout.write(f'Janelas de publicação configuradas: {summary}.')
            elif options['prepare_only']:
                self.stdout.write(
                    'Modo de preparação: o produto e o link afiliado serão validados; '
                    'nenhuma mensagem será enviada.'
                )
            else:
                self.stdout.write(
                    self.style.WARNING(
                        'Modo de observação: nenhum link será gerado e nenhuma mensagem será enviada. '
                        'Use --send para ativar o fluxo automático.'
                    )
                )

            skip_rescan = (
                options['once']
                and (options['send'] or options['prepare_only'])
                and IncomingAffiliateOffer.objects.filter(
                    source_group__in=source_groups,
                    status__in=(
                        (IncomingOfferStatus.PENDING, IncomingOfferStatus.PREPARED)
                        if options['send']
                        else (IncomingOfferStatus.PENDING,)
                    ),
                ).exists()
            )
            if skip_rescan:
                self.stdout.write(
                    'Já existe uma oferta pendente; usando a leitura inicial para validar as origens.'
                )

            last_window_notice = ''
            last_clicks_sync_ts = 0.0
            clicks_sync_interval = max(
                300,
                int(getattr(settings, 'AFFILIATE_BOT_CLICKS_SYNC_INTERVAL_SECONDS', 1800)),
            )
            source_fail_counts = {}
            source_paused_until = {}
            source_pause_seconds = 1800
            from selenium.common.exceptions import InvalidSessionIdException, NoSuchWindowException, WebDriverException
            while True:
                try:
                    # Verifica rapidamente se a sessão do Chrome/WhatsApp ainda está viva
                    _ = browser.window_handles
                except (InvalidSessionIdException, NoSuchWindowException, WebDriverException):
                    self.stdout.write(
                        self.style.WARNING(
                            'Sessão do Chrome/WhatsApp desconectada; tentando reconectar em 20s...'
                        )
                    )
                    try:
                        disconnect_automation_browser(browser)
                    except Exception:
                        pass
                    time.sleep(20)
                    try:
                        browser = open_automation_browser()
                        whatsapp_tab = browser.current_window_handle
                        self.stdout.write(self.style.SUCCESS('Reconectado ao Chrome dedicado (9222).'))
                    except Exception as rec_exc:
                        self.stdout.write(
                            self.style.WARNING(f'Ainda aguardando Chrome (9222): {rec_exc}')
                        )
                    continue
                # Sincroniza cliques oficiais periodicamente (a cada 30 min por padrão)
                if not options['once'] and (time.monotonic() - last_clicks_sync_ts) >= clicks_sync_interval:
                    try:
                        from apps.publications.affiliate_watcher import get_enabled_stores
                        from apps.publications.click_sync import sync_official_click_stats
                        sync_official_click_stats(
                            browser=browser,
                            fallback_tab=whatsapp_tab,
                            stores=get_enabled_stores(),
                        )
                        try:
                            from apps.publications.vitrine_sync import sync_vitrine_to_github
                            sync_vitrine_to_github(max_age_hours=48)
                        except Exception as v_exc:
                            self.stdout.write(
                                self.style.WARNING(f'Aviso ao sincronizar vitrine online: {v_exc}')
                            )
                        try:
                            from apps.publications.affiliate_watcher import sync_vip_group_members_count
                            sync_vip_group_members_count(browser, whatsapp_tab)
                        except Exception as m_exc:
                            self.stdout.write(
                                self.style.WARNING(f'Aviso ao ler membros do grupo VIP: {m_exc}')
                            )
                        try:
                            if 'shopee' in get_enabled_stores():
                                from apps.publications.shopee_provider import enqueue_shopee_high_commission_offers
                                extra_items = enqueue_shopee_high_commission_offers(max_new=5)
                                if extra_items:
                                    self.stdout.write(
                                        self.style.SUCCESS(
                                            f'Shopee Comissão Extra (API): {len(extra_items)} oferta(s) de alta comissão adicionada(s) à fila.'
                                        )
                                    )
                        except Exception as s_exc:
                            self.stdout.write(
                                self.style.WARNING(f'Aviso no garimpo Shopee Comissão Extra: {s_exc}')
                            )
                        try:
                            if 'aliexpress' in get_enabled_stores():
                                from apps.publications.aliexpress_provider import enqueue_aliexpress_high_commission_offers
                                ali_items = enqueue_aliexpress_high_commission_offers(max_new=5)
                                if ali_items:
                                    self.stdout.write(
                                        self.style.SUCCESS(
                                            f'AliExpress (API): {len(ali_items)} oferta(s) adicionada(s) à fila.'
                                        )
                                    )
                        except Exception as a_exc:
                            self.stdout.write(
                                self.style.WARNING(f'Aviso no garimpo AliExpress (API): {a_exc}')
                            )
                        try:
                            if 'amazon' in get_enabled_stores():
                                from apps.publications.amazon_provider import enqueue_amazon_deals_offers
                                amz_items = enqueue_amazon_deals_offers(
                                    browser=browser,
                                    fallback_tab=whatsapp_tab,
                                    max_new=6,
                                    cooldown_hours=6.0,
                                )
                                if amz_items:
                                    self.stdout.write(
                                        self.style.SUCCESS(
                                            f'Amazon Ofertas (Auto): {len(amz_items)} oferta(s) adicionada(s) à fila.'
                                        )
                                    )
                        except Exception as amz_exc:
                            self.stdout.write(
                                self.style.WARNING(f'Aviso no garimpo automático Amazon: {amz_exc}')
                            )
                        try:
                            from pathlib import Path
                            from django.conf import settings as dj_settings
                            from django.utils import timezone as dj_tz
                            today_key = dj_tz.localdate().isoformat()
                            pins_flag = Path(dj_settings.BASE_DIR) / 'media' / 'pins' / today_key / 'pins_manifest.json'
                            if not pins_flag.exists():
                                from apps.publications.pinterest_publisher import (
                                    export_daily_social_pins,
                                    has_pinterest_api_credentials,
                                )
                                pin_res = export_daily_social_pins(
                                    limit=6,
                                    include_stories=True,
                                    publish_api=has_pinterest_api_credentials(),
                                )
                                if pin_res.get('generated'):
                                    self.stdout.write(
                                        self.style.SUCCESS(
                                            f'Criativos diários (Pinterest/Stories): {pin_res["generated"]} oferta(s) em {pin_res["output_dir"]}.'
                                        )
                                    )
                            stories_flag = Path(dj_settings.BASE_DIR) / 'media' / 'stories' / today_key / 'stories_manifest.json'
                            if not stories_flag.exists():
                                from apps.publications.card_generator import export_daily_whatsapp_stories
                                st_res = export_daily_whatsapp_stories(limit=6)
                                if st_res.get('generated'):
                                    self.stdout.write(
                                        self.style.SUCCESS(
                                            f'Stories WhatsApp (1080x1920): {st_res["generated"]} imagem(ns) gerada(s) em {st_res["output_dir"]}.'
                                        )
                                    )
                            videos_flag = Path(dj_settings.BASE_DIR) / 'media' / 'videos' / today_key / 'videos_manifest.json'
                            if not videos_flag.exists():
                                from apps.publications.video_generator import export_daily_short_videos
                                vid_res = export_daily_short_videos(limit=3)
                                if vid_res.get('generated'):
                                    self.stdout.write(
                                        self.style.SUCCESS(
                                            f'Vídeos curtos diários (TikTok/Reels/Shorts): {vid_res["generated"]} MP4(s) em {vid_res["output_dir"]}.'
                                        )
                                    )
                            if videos_flag.exists():
                                from apps.publications.youtube_publisher import (
                                    is_youtube_shorts_enabled,
                                    publish_daily_shorts,
                                )
                                if is_youtube_shorts_enabled():
                                    yt_res = publish_daily_shorts(date_key=today_key)
                                    if yt_res.get('uploaded'):
                                        self.stdout.write(
                                            self.style.SUCCESS(
                                                f'YouTube Shorts: {yt_res["uploaded"]} vídeo(s) publicado(s) automaticamente.'
                                            )
                                        )
                                from apps.publications.tiktok_publisher import (
                                    has_tiktok_api_credentials,
                                    is_tiktok_autopost_enabled,
                                    publish_pending_daily_tiktok_videos,
                                )
                                if is_tiktok_autopost_enabled() and has_tiktok_api_credentials():
                                    tt_res = publish_pending_daily_tiktok_videos(max_uploads=3)
                                    if tt_res.get('uploaded'):
                                        self.stdout.write(
                                            self.style.SUCCESS(
                                                f'TikTok API: {tt_res["uploaded"]} vídeo(s) enviado(s) automaticamente.'
                                            )
                                        )
                        except Exception as m_exc:
                            self.stdout.write(
                                self.style.WARNING(f'Aviso na exportação diária de Pins/Vídeos: {m_exc}')
                            )
                        last_clicks_sync_ts = time.monotonic()
                    except Exception as exc:
                        last_clicks_sync_ts = time.monotonic()
                        self.stdout.write(
                            self.style.WARNING(f'Aviso ao sincronizar cliques oficiais: {exc}')
                        )

                # Disparo agendado do banner promocional de convite para o grupo VIP (1x por turno)
                if options['send'] and not options['once']:
                    try:
                        from apps.publications.affiliate_watcher import (
                            send_scheduled_daily_stories_to_relay,
                            send_scheduled_vip_invite_posts,
                            send_scheduled_vip_polls,
                        )
                        sent_invites = send_scheduled_vip_invite_posts(browser, whatsapp_tab)
                        if sent_invites:
                            self.stdout.write(
                                self.style.SUCCESS(
                                    f'Banner de convite VIP enviado para {sent_invites} grupo(s) neste turno.'
                                )
                            )
                        if send_scheduled_vip_polls(browser, whatsapp_tab):
                            self.stdout.write(
                                self.style.SUCCESS(
                                    'Enquete semanal automática publicada no grupo VIP.'
                                )
                            )
                        relayed_stories = send_scheduled_daily_stories_to_relay(browser, whatsapp_tab)
                        if relayed_stories:
                            self.stdout.write(
                                self.style.SUCCESS(
                                    f'Stories diários: {relayed_stories} imagem(ns) + link enviadas automaticamente para Estudos wilson.'
                                )
                            )
                    except (InvalidSessionIdException, NoSuchWindowException, WebDriverException):
                        continue
                    except Exception as inv_exc:
                        self.stdout.write(
                            self.style.WARNING(f'Aviso no disparo do banner de convite VIP: {inv_exc}')
                        )
                if all_groups_mode:
                    current_sources = source_groups
                else:
                    configured_groups = get_whatsapp_groups()
                    current_sources = get_source_group_names(configured_groups)
                    if options['source_group']:
                        current_sources = [
                            source for source in current_sources
                            if source == options['source_group']
                        ]
                if not current_sources:
                    raise CommandError(
                        'Todos os grupos de origem foram removidos. Configure ao menos uma origem.'
                    )
                active_sources = set(current_sources)
                seen_links_by_group = {
                    group: links for group, links in seen_links_by_group.items()
                    if group in active_sources
                }
                # --- 1. Processar primeiro as ofertas pendentes na fila ---
                if options['send'] or options['prepare_only']:
                    processed = 0
                    while not options['once'] or processed == 0:
                        if options['send'] and daily_publication_count() >= daily_limit:
                            if last_window_notice != 'daily_limit':
                                self.stdout.write('Teto diário alcançado; links novos ficam na fila.')
                                last_window_notice = 'daily_limit'
                            break
                        if options['send'] and not options['once']:
                            window_status = current_publish_window_status()
                            if not window_status['can_publish']:
                                if last_window_notice != window_status['reason']:
                                    self.stdout.write(window_status['reason'])
                                    last_window_notice = window_status['reason']
                                break
                            last_window_notice = ''
                        if all_groups_mode:
                            sources_to_query = source_groups
                        else:
                            configured_sources = get_source_group_names(get_whatsapp_groups())
                            if options['source_group']:
                                configured_sources = [
                                    source for source in configured_sources
                                    if source == options['source_group']
                                ]
                            sources_to_query = configured_sources
                        statuses_to_process = (
                            (IncomingOfferStatus.PENDING, IncomingOfferStatus.PREPARED)
                            if options['send']
                            else (IncomingOfferStatus.PENDING,)
                        )
                        cleared_pending = reset_overflow_pending_queue()
                        if cleared_pending:
                            self.stdout.write(
                                f'Fila pendente passou de 50 links: {cleared_pending} links antigos zerados para priorizar ofertas novas.'
                            )
                        pending = select_next_pending_offer(
                            IncomingAffiliateOffer.objects.filter(
                                source_group__in=sources_to_query,
                                status__in=statuses_to_process,
                            )
                        )
                        if not pending:
                            break

                        if send_all_groups_mode:
                            target_groups = [
                                g for g in source_groups
                                if g != pending.source_group
                            ]
                        else:
                            configured_groups = get_whatsapp_groups()
                            target_groups = get_destination_groups(
                                configured_groups,
                                channel_mode=channel_mode,
                            )
                        if options['send'] and not target_groups:
                            raise CommandError(
                                'Nenhum grupo de destino está configurado; envio interrompido.'
                            )
                        if options['send']:
                            wait_for_publish_window()
                        # Abre uma aba temporária para o Mercado Livre apenas durante
                        # o acolhimento da oferta e fecha assim que terminar para não
                        # acumular memória/cache no Chrome.
                        raw_handles = getattr(browser, 'window_handles', None)
                        handles_before = (
                            set(raw_handles)
                            if isinstance(raw_handles, (list, tuple, set))
                            else set()
                        )
                        browser.switch_to.new_window('tab')
                        affiliate_tab = browser.current_window_handle
                        self.stdout.write(f'Processando oferta recebida: {pending.source_link}')
                        try:
                            result = process_offer(
                                pending,
                                browser,
                                whatsapp_tab,
                                affiliate_tab,
                                target_groups,
                                publish=options['send'],
                            )
                        finally:
                            close_automation_tab(
                                browser,
                                tab_handle=affiliate_tab,
                                fallback_tab=whatsapp_tab,
                                handles_before=handles_before,
                            )
                            affiliate_tab = None
                        self.stdout.write(result)
                        processed += 1
                        pending.refresh_from_db()
                        if pending.status == IncomingOfferStatus.PREPARED and options['send']:
                            # Oferta adiada aguardando janela/cooldown dos grupos; sai do loop interno até o próximo ciclo
                            break
                        if pending.status in (
                            IncomingOfferStatus.FAILED,
                            IncomingOfferStatus.UNCERTAIN,
                        ):
                            self.stdout.write(
                                self.style.WARNING(
                                    f'Aviso: Oferta não concluída ({pending.error_message or result}). '
                                    'Status registrado no banco de dados. Continuando monitoramento...'
                                )
                            )

                if options['once']:
                    break

                # --- 2. Varrer os grupos para identificar novas ofertas ---
                if not skip_rescan:
                    now_mono = time.monotonic()
                    for source_group in current_sources:
                        if now_mono < source_paused_until.get(source_group, 0):
                            continue
                        try:
                            browser.switch_to.window(whatsapp_tab)
                        except (InvalidSessionIdException, NoSuchWindowException, WebDriverException):
                            break
                        try:
                            if source_group not in seen_links_by_group:
                                initial_offers = read_group_offers(browser, source_group)
                                record_startup_baseline(initial_offers, source_group)
                                seen_links_by_group[source_group] = set(initial_offers)
                                source_fail_counts[source_group] = 0
                                self.stdout.write(
                                    self.style.WARNING(
                                        f'Nova origem “{source_group}”; links atuais registrados como histórico.'
                                    )
                                )
                                continue

                            offers = read_group_offers(browser, source_group)
                            source_fail_counts[source_group] = 0
                            seen_links = seen_links_by_group[source_group]
                            unseen_offers = {
                                link: coupon
                                for link, coupon in offers.items()
                                if link not in seen_links
                            }
                            seen_links.update(unseen_offers)
                            new_offers = record_new_offers(unseen_offers, source_group)
                            for offer in new_offers:
                                self.stdout.write(
                                    f'Novo link registrado em “{source_group}”: {offer.source_link}'
                                )
                        except (InvalidSessionIdException, NoSuchWindowException):
                            break
                        except Exception as exc:
                            fails = source_fail_counts.get(source_group, 0) + 1
                            source_fail_counts[source_group] = fails
                            if fails >= 3:
                                source_paused_until[source_group] = time.monotonic() + source_pause_seconds
                                source_fail_counts[source_group] = 0
                                self.stdout.write(
                                    self.style.WARNING(
                                        f'Origem "{source_group}" pausada por 30 min após 3 falhas seguidas ao abrir ({exc}).'
                                    )
                                )
                            else:
                                self.stdout.write(
                                    self.style.WARNING(
                                        f'Aviso ao verificar "{source_group}": {exc}. Continuando...'
                                    )
                                )

                time.sleep(poll_interval)
        except AffiliateAutomationError as exc:
            raise CommandError(str(exc)) from exc
        except KeyboardInterrupt:
            self.stdout.write('\nMonitor interrompido pelo usuário.')
        finally:
            try:
                if browser:
                    disconnect_automation_browser(browser)
            finally:
                release_process_lock(lock_file)
