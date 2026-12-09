"""
Disparador oficial de ofertas para grupos do Telegram via Telethon (API MTProto).
Segue o mesmo padrão do WhatsApp: mensagem formatada com link de afiliado e convite VIP,
controle de duplicidade, cota diária (10-15/dia), intervalo anti-spam e registro em PublicationDelivery.
"""

import asyncio
import logging
import random
import re
import time
import unicodedata
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

_TELEGRAM_GROUP_SKIP_UNTIL = {}


def get_telegram_session_path():
    sessions_dir = Path(settings.BASE_DIR) / '.telegram_sessions'
    sessions_dir.mkdir(parents=True, exist_ok=True)
    session_name = (getattr(settings, 'TELEGRAM_SESSION_NAME', 'santana_telegram') or 'santana_telegram').strip()
    return sessions_dir / session_name


def get_telegram_target_groups():
    raw = (getattr(settings, 'TELEGRAM_TARGET_GROUPS', '') or '').strip()
    if not raw:
        return []
    groups = []
    for part in raw.split('|'):
        name = part.strip()
        if name and name not in groups:
            groups.append(name)
    return groups


def format_telegram_group_label(group_name):
    name = (group_name or '').strip()
    if name.startswith('[Telegram] '):
        return name
    return f'[Telegram] {name}'


def normalize_telegram_name(name):
    """
    Normaliza títulos de grupos do Telegram incluindo letras Unicode estilizadas
    (ex.: 📢𝗣𝗥𝗜𝗠𝗘 𝗡𝗘𝗧𝗪𝗢𝗥𝗞 𝗗𝗜𝗩𝗨𝗟𝗚𝗔𝗖̧𝗔̃Olll -> 'prime network divulgacaolll').
    """
    if not name or not isinstance(name, str):
        return ''
    # NFKD converte fontes matemáticas/negrito (𝗣𝗥𝗜𝗠𝗘 -> PRIME) e separa acentos
    decomposed = unicodedata.normalize('NFKD', name)
    cleaned = ''.join(
        ch for ch in decomposed
        if not unicodedata.combining(ch) and ord(ch) <= 0xFFFF
    )
    cleaned = re.sub(r'[\u2190-\u21ff\u2300-\u23ff\u2600-\u27bf\u2b00-\u2bff]+', ' ', cleaned)
    cleaned = re.sub(r'[^a-zA-Z0-9\s]', ' ', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip().lower()
    return cleaned


def is_telegram_group_match(actual_title, expected_name):
    actual = normalize_telegram_name(actual_title)
    expected = normalize_telegram_name(expected_name)
    if not actual or not expected:
        return False
    if actual == expected:
        return True
    if len(expected) >= 8 and (actual.startswith(expected) or expected in actual):
        return True
    return False


def is_telegram_configured():
    if not getattr(settings, 'TELEGRAM_ENABLED', True):
        return False
    api_id = str(getattr(settings, 'TELEGRAM_API_ID', '') or '').strip()
    api_hash = str(getattr(settings, 'TELEGRAM_API_HASH', '') or '').strip()
    return bool(api_id.isdigit() and api_hash and get_telegram_target_groups())


def is_telegram_session_ready():
    if not is_telegram_configured():
        return False
    session_file = Path(f'{get_telegram_session_path()}.session')
    return session_file.exists()


def _within_active_hours():
    raw = (getattr(settings, 'TELEGRAM_ACTIVE_HOURS', '08:00-22:00') or '').strip()
    if not raw or '-' not in raw:
        return True
    try:
        start_part, end_part = raw.split('-', 1)
        sh, sm = [int(x) for x in start_part.strip().split(':')]
        eh, em = [int(x) for x in end_part.strip().split(':')]
        local_now = timezone.localtime(timezone.now())
        now_mins = local_now.hour * 60 + local_now.minute
        return (sh * 60 + sm) <= now_mins <= (eh * 60 + em)
    except ValueError:
        return True


def _format_message_for_telegram(message, affiliate_url, tracked_url):
    text = message.replace(affiliate_url, tracked_url) if tracked_url and tracked_url != affiliate_url else message
    vip_invite_link = (getattr(settings, 'AFFILIATE_BOT_VIP_INVITE_LINK', '') or '').strip()
    vip_group_name = (getattr(settings, 'AFFILIATE_BOT_VIP_GROUP_NAME', 'Garimpo de Ofertas') or 'Garimpo de Ofertas').strip()
    if vip_invite_link and vip_invite_link not in text:
        text = (
            f'{text}\n\n'
            f'🔥 *Receba mais ofertas como essa no nosso grupo VIP {vip_group_name.upper()}:*\n'
            f'{vip_invite_link}'
        )
    # Converte negrito padrão WhatsApp (*texto*) para Markdown do Telegram (**texto**)
    text = re.sub(r'(?<!\*)\*([^*\n]+?)\*(?!\*)', r'**\1**', text)
    return text


async def _send_batch_async(api_id, api_hash, session_path, group_payloads):
    from telethon import TelegramClient
    from telethon.errors import (
        ChatWriteForbiddenError,
        FloodWaitError,
        SlowModeWaitError,
        UserBannedInChannelError,
    )

    results = []
    client = TelegramClient(str(session_path), int(api_id), api_hash)
    await client.connect()
    try:
        if not await client.is_user_authorized():
            logger.warning(
                'Sessão do Telegram ainda não autorizada. Execute "python manage.py setup_telegram" para fazer login.'
            )
            return results

        dialogs = await client.get_dialogs(limit=250)
        dialog_entries = [
            (d.name or '', d.entity)
            for d in dialogs
            if d.is_group or d.is_channel
        ]

        for entry in group_payloads:
            group_name = entry['group_name']
            message_text = entry['message']
            matched_entity = None
            matched_title = ''

            target_username = group_name[1:].strip().lower() if group_name.startswith('@') else ''
            for title, entity in dialog_entries:
                if target_username:
                    entity_username = (getattr(entity, 'username', None) or '').strip().lower()
                    if entity_username and entity_username == target_username:
                        matched_entity = entity
                        matched_title = title
                        break
                elif is_telegram_group_match(title, group_name):
                    matched_entity = entity
                    matched_title = title
                    break

            if matched_entity is None:
                results.append({
                    'group_name': group_name,
                    'status': 'skip',
                    'cooldown_sec': 1800,
                    'error': f'Grupo Telegram “{group_name}” não encontrado na sua conta.',
                })
                continue

            try:
                await client.send_message(
                    matched_entity,
                    message_text,
                    parse_mode='md',
                    link_preview=True,
                )
                results.append({
                    'group_name': group_name,
                    'matched_title': matched_title,
                    'status': 'success',
                    'error': '',
                })
                await asyncio.sleep(random.uniform(2.5, 5.5))
            except FloodWaitError as flood_exc:
                wait_sec = int(getattr(flood_exc, 'seconds', 300) or 300)
                results.append({
                    'group_name': group_name,
                    'status': 'skip',
                    'cooldown_sec': max(300, wait_sec + 60),
                    'error': f'FloodWait do Telegram ({wait_sec}s); pausando grupo temporariamente.',
                })
            except SlowModeWaitError as slow_exc:
                wait_sec = int(getattr(slow_exc, 'seconds', 300) or 300)
                results.append({
                    'group_name': group_name,
                    'status': 'skip',
                    'cooldown_sec': max(300, wait_sec + 30),
                    'error': f'Modo lento ativo no grupo ({wait_sec}s); aguardando próximo ciclo.',
                })
            except (ChatWriteForbiddenError, UserBannedInChannelError) as perm_exc:
                results.append({
                    'group_name': group_name,
                    'status': 'skip',
                    'cooldown_sec': 3600,
                    'error': f'Sem permissão de envio no grupo Telegram: {perm_exc}',
                })
            except Exception as exc:
                results.append({
                    'group_name': group_name,
                    'status': 'failed',
                    'error': str(exc)[:400],
                })
    finally:
        await client.disconnect()

    return results


def dispatch_offer_to_telegram(message, affiliate_url, offer_store=None, inbox=None, publication=None):
    """
    Dispara uma oferta padronizada para os grupos configurados no Telegram
    (quando TELEGRAM_API_ID, TELEGRAM_API_HASH e a sessão local estiverem prontos).
    Retorna lista de resultados de envio.
    """
    if not is_telegram_session_ready():
        return []

    if not _within_active_hours():
        logger.info('Telegram fora do horário ativo (%s); aguardando.', getattr(settings, 'TELEGRAM_ACTIVE_HOURS', '08:00-22:00'))
        return []

    from .affiliate_watcher import resolve_whatsapp_dispatch_url
    from .models import PublicationDelivery, PublicationDeliveryStatus
    from .product_urls import STORE_MERCADOLIVRE

    target_groups = get_telegram_target_groups()
    if not target_groups:
        return []

    daily_limit = max(1, int(getattr(settings, 'TELEGRAM_GROUP_DAILY_LIMIT', 15)))
    cooldown_minutes = max(0, int(getattr(settings, 'TELEGRAM_GROUP_COOLDOWN_MINUTES', 25)))
    today_date = timezone.localdate()
    now = timezone.now()
    now_mono = time.monotonic()

    tracked_url = resolve_whatsapp_dispatch_url(
        affiliate_url,
        store=offer_store or STORE_MERCADOLIVRE,
        inbox=inbox,
        channel='telegram_grupo',
    )
    tg_message = _format_message_for_telegram(message, affiliate_url, tracked_url)

    group_payloads = []
    for group_name in target_groups:
        if _TELEGRAM_GROUP_SKIP_UNTIL.get(group_name, 0.0) > now_mono:
            continue

        delivery_label = format_telegram_group_label(group_name)

        if publication and PublicationDelivery.objects.filter(
            publication=publication,
            target_group_name=delivery_label,
            status=PublicationDeliveryStatus.SUCCESS,
        ).exists():
            continue

        sent_today = PublicationDelivery.objects.filter(
            target_group_name=delivery_label,
            status=PublicationDeliveryStatus.SUCCESS,
            sent_at__date=today_date,
        ).count()
        if sent_today >= daily_limit:
            logger.info('Grupo Telegram “%s” atingiu limite diário (%s/%s); pulando.', group_name, sent_today, daily_limit)
            continue

        if cooldown_minutes > 0:
            cooldown_since = now - timedelta(minutes=cooldown_minutes)
            if PublicationDelivery.objects.filter(
                target_group_name=delivery_label,
                status=PublicationDeliveryStatus.SUCCESS,
                sent_at__gte=cooldown_since,
            ).exists():
                continue

        group_payloads.append({
            'group_name': group_name,
            'delivery_label': delivery_label,
            'message': tg_message,
        })

    if not group_payloads:
        return []

    api_id = str(getattr(settings, 'TELEGRAM_API_ID', '')).strip()
    api_hash = str(getattr(settings, 'TELEGRAM_API_HASH', '')).strip()
    session_path = get_telegram_session_path()

    try:
        loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            raw_results = loop.run_until_complete(
                _send_batch_async(api_id, api_hash, session_path, group_payloads)
            )
        finally:
            asyncio.set_event_loop(None)
            loop.close()
    except Exception:
        logger.warning('Falha ao executar lote de envio no Telegram; WhatsApp segue normalmente.', exc_info=True)
        return []

    final_results = []
    for res in raw_results:
        g_name = res['group_name']
        delivery_label = format_telegram_group_label(g_name)
        status_val = res['status']
        if status_val == 'success':
            _TELEGRAM_GROUP_SKIP_UNTIL.pop(g_name, None)
            if publication:
                PublicationDelivery.objects.create(
                    publication=publication,
                    incoming_offer=inbox,
                    target_group_name=delivery_label,
                    target_group_jid='telegram',
                    affiliate_url=tracked_url,
                    is_bait=False,
                    tracking_channel='telegram_grupo',
                    status=PublicationDeliveryStatus.SUCCESS,
                    error_message='',
                    sent_at=timezone.now(),
                )
            logger.info('Oferta publicada no Telegram em “%s”.', res.get('matched_title') or g_name)
            final_results.append({'group': delivery_label, 'success': True})
        elif status_val == 'skip':
            _TELEGRAM_GROUP_SKIP_UNTIL[g_name] = time.monotonic() + int(res.get('cooldown_sec', 1800))
            logger.warning('Telegram pulou “%s”: %s', g_name, res.get('error', ''))
        else:
            if publication:
                PublicationDelivery.objects.create(
                    publication=publication,
                    incoming_offer=inbox,
                    target_group_name=delivery_label,
                    target_group_jid='telegram',
                    affiliate_url=tracked_url,
                    is_bait=False,
                    tracking_channel='telegram_grupo',
                    status=PublicationDeliveryStatus.FAILED,
                    error_message=res.get('error', '')[:500],
                    sent_at=timezone.now(),
                )
            logger.error('Falha ao publicar no Telegram em “%s”: %s', g_name, res.get('error', ''))
            final_results.append({'group': delivery_label, 'success': False, 'error': res.get('error', '')})

    return final_results
