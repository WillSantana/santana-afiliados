"""
Views de Publicações Promocionais e Disparo WhatsApp
Especificação V1.0 - Seção 3.11 (GET /api/publications/)
"""

import os
import subprocess
import tempfile
import time
import urllib.request
from collections import Counter
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Max, Q
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from .models import (
    IncomingAffiliateOffer,
    IncomingOfferStatus,
    Publication,
    PublicationDelivery,
    PublicationDeliveryStatus,
    PublicationStatus,
    WhatsAppGroup,
    WhatsAppGroupConfiguration,
    WhatsAppGroupRole,
)
from .group_config import (
    GROUP_JID_PATTERN,
    get_destination_groups,
    get_source_group_names,
    get_whatsapp_groups,
)
from .serializers import (
    GeneratePublicationSerializer,
    IncomingAffiliateOfferSerializer,
    PublicationDeliverySerializer,
    PublicationSerializer,
)
from .services import WhatsAppDispatcherService
from apps.catalog.models import ProductOffer, ProductStatus


class PublicationViewSet(viewsets.ModelViewSet):
    """
    Gerenciamento de publicações preparadas para canais autorizados (WhatsApp).
    Endpoints:
    - GET /api/publications/
    - POST /api/publications/generate/
    - POST /api/publications/{id}/publish/
    - GET /api/publications/whatsapp-config/
    - POST /api/publications/test-whatsapp/
    - POST /api/publications/dispatch-next/
    """
    queryset = Publication.objects.all()
    serializer_class = PublicationSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        channel = self.request.query_params.get('channel')
        status_filter = self.request.query_params.get('status')
        if channel:
            queryset = queryset.filter(channel=channel)
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        return queryset

    @action(detail=False, methods=['get'], url_path='incoming-offers')
    def incoming_offers(self, request):
        groups = get_whatsapp_groups()
        source_groups = get_source_group_names(groups)
        offers = IncomingAffiliateOffer.objects.filter(
            source_group__in=source_groups,
        ).exclude(
            Q(error_message__icontains='social')
            | Q(error_message__icontains='/social/')
        ).exclude(
            source_link__icontains='/social/'
        ).select_related('product').order_by('-received_at')
        counts = Counter(offers.values_list('status', flat=True))
        statuses = {
            status_value: counts.get(status_value, 0)
            for status_value, _ in IncomingOfferStatus.choices
        }
        today_sent = IncomingAffiliateOffer.objects.filter(
            status__in=(IncomingOfferStatus.PUBLISHED, IncomingOfferStatus.UNCERTAIN),
            published_at__date=timezone.localdate(),
        ).count()
        serializer = IncomingAffiliateOfferSerializer(offers[:150], many=True)
        return Response({
            'source_groups': source_groups,
            'source_group': source_groups[0] if source_groups else '',
            'target_groups': [
                group['name'] for group in get_destination_groups(groups)
            ],
            'daily_limit': getattr(settings, 'AFFILIATE_BOT_DAILY_LIMIT', 20),
            'today_sent': today_sent,
            'statuses': statuses,
            'bot_running': self._is_bot_running(),
            'chrome_connected': self._is_chrome_connected(),
            'results': serializer.data,
        })

    _bot_proc_cache = {'checked_at': 0.0, 'running': False}

    def _is_bot_running(self):
        lock_path = Path(tempfile.gettempdir()) / 'SantanaAfiliadosBot' / 'whatsapp-offer-monitor.lock'
        if lock_path.exists():
            try:
                f = lock_path.open('a+b')
                if os.name == 'nt':
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                f.close()
            except Exception:
                return True

        # Fallback: se o monitor foi iniciado em outra sessão/TEMP no Windows,
        # verifica diretamente se existe um processo Python executando o comando.
        now = time.monotonic()
        if now - self._bot_proc_cache['checked_at'] < 5.0:
            return self._bot_proc_cache['running']

        running = False
        if os.name == 'nt':
            try:
                out = subprocess.check_output(
                    [
                        'powershell',
                        '-NoProfile',
                        '-Command',
                        "(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*monitor_whatsapp_offers*' } | Measure-Object).Count",
                    ],
                    text=True,
                    timeout=3,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                )
                running = int((out or '0').strip() or '0') > 0
            except Exception:
                running = False

        self._bot_proc_cache['checked_at'] = now
        self._bot_proc_cache['running'] = running
        return running

    def _is_chrome_connected(self):
        try:
            req = urllib.request.Request('http://127.0.0.1:9222/json/version')
            with urllib.request.urlopen(req, timeout=0.8) as resp:
                return resp.status == 200
        except Exception:
            return False

    @action(detail=False, methods=['get'], url_path='dashboard')
    def dashboard(self, request):
        from .monthly_stats import (
            compute_site_offer_analysis,
            get_current_month_bounds,
            select_standout_offers,
            sync_monthly_delivery_summaries,
        )

        from .telegram_dispatcher import (
            format_telegram_group_label,
            get_telegram_target_groups,
            is_telegram_configured,
            is_telegram_session_ready,
        )

        groups = get_whatsapp_groups()
        source_groups = get_source_group_names(groups)
        dest_groups = [g['name'] for g in get_destination_groups(groups)]
        telegram_raw_groups = get_telegram_target_groups()
        telegram_dest_labels = [
            format_telegram_group_label(name) for name in telegram_raw_groups
        ]
        all_dest_groups = list(dict.fromkeys(dest_groups + telegram_dest_labels))

        month_bounds = get_current_month_bounds()
        month_start = month_bounds['month_start']
        monthly_history = sync_monthly_delivery_summaries()

        all_offers = IncomingAffiliateOffer.objects.exclude(
            Q(error_message__icontains='social')
            | Q(error_message__icontains='/social/')
        ).exclude(
            source_link__icontains='/social/'
        )
        month_offers = all_offers.filter(received_at__gte=month_start)
        total_offers = month_offers.count()
        counts = Counter(month_offers.values_list('status', flat=True))
        live_pending_offers = all_offers.filter(status=IncomingOfferStatus.PENDING).count()

        month_deliveries = PublicationDelivery.objects.filter(sent_at__gte=month_start)
        total_deliveries = month_deliveries.count()
        deliveries_success = month_deliveries.filter(status=PublicationDeliveryStatus.SUCCESS).count()
        deliveries_failed = month_deliveries.filter(status=PublicationDeliveryStatus.FAILED).count()
        deliveries_uncertain = month_deliveries.filter(status=PublicationDeliveryStatus.UNCERTAIN).count()

        incoming_affiliate_urls = set(
            month_offers.exclude(affiliate_url='').values_list('affiliate_url', flat=True)
        )
        product_affiliate_urls = set(
            ProductOffer.objects.filter(discovered_at__gte=month_start)
            .exclude(affiliate_url='')
            .values_list('affiliate_url', flat=True)
        )
        affiliates_count = len(incoming_affiliate_urls | product_affiliate_urls)
        today = timezone.localdate()
        today_sent = month_deliveries.filter(
            status=PublicationDeliveryStatus.SUCCESS,
            sent_at__date=today,
        ).count()

        group_stats_rows = (
            month_deliveries.values('target_group_name')
            .annotate(
                total_success=Count('id', filter=Q(status=PublicationDeliveryStatus.SUCCESS)),
                today_success=Count(
                    'id',
                    filter=Q(status=PublicationDeliveryStatus.SUCCESS, sent_at__date=today),
                ),
                total_failed=Count('id', filter=Q(status=PublicationDeliveryStatus.FAILED)),
                last_sent_at=Max('sent_at', filter=Q(status=PublicationDeliveryStatus.SUCCESS)),
            )
        )
        dest_group_set = set(all_dest_groups)
        telegram_label_set = set(telegram_dest_labels)
        stats_by_name = {
            row['target_group_name']: {
                'group_name': row['target_group_name'],
                'channel': 'telegram' if row['target_group_name'] in telegram_label_set or str(row['target_group_name']).startswith('[Telegram]') else 'whatsapp',
                'today_success': row['today_success'],
                'total_success': row['total_success'],
                'total_failed': row['total_failed'],
                'last_sent_at': row['last_sent_at'].isoformat() if row['last_sent_at'] else None,
            }
            for row in group_stats_rows
            if row['target_group_name'] and row['target_group_name'] in dest_group_set
        }
        for dest_name in all_dest_groups:
            stats_by_name.setdefault(
                dest_name,
                {
                    'group_name': dest_name,
                    'channel': 'telegram' if dest_name in telegram_label_set else 'whatsapp',
                    'today_success': 0,
                    'total_success': 0,
                    'total_failed': 0,
                    'last_sent_at': None,
                },
            )
        posts_by_group = sorted(
            stats_by_name.values(),
            key=lambda item: (-item['total_success'], -item['today_success'], item['group_name'].casefold()),
        )

        telegram_deliveries_month = month_deliveries.filter(
            Q(tracking_channel='telegram_grupo') | Q(target_group_name__startswith='[Telegram]')
        )
        telegram_sent_today = telegram_deliveries_month.filter(
            status=PublicationDeliveryStatus.SUCCESS,
            sent_at__date=today,
        ).count()
        telegram_sent_month = telegram_deliveries_month.filter(
            status=PublicationDeliveryStatus.SUCCESS,
        ).count()
        telegram_failed_month = telegram_deliveries_month.filter(
            status=PublicationDeliveryStatus.FAILED,
        ).count()
        telegram_status = {
            'enabled': bool(getattr(settings, 'TELEGRAM_ENABLED', True)),
            'configured': is_telegram_configured(),
            'session_ready': is_telegram_session_ready(),
            'groups_count': len(telegram_raw_groups),
            'daily_limit_per_group': int(getattr(settings, 'TELEGRAM_GROUP_DAILY_LIMIT', 15)),
            'sent_today': telegram_sent_today,
            'sent_month': telegram_sent_month,
            'failed_month': telegram_failed_month,
        }

        from datetime import timedelta
        from .affiliate_watcher import (
            current_publish_window_status,
            daily_publication_count,
            get_enabled_stores,
            parse_store_daily_quotas,
        )
        from .models import StoreClickStats
        from .product_urls import (
            STORE_ALIEXPRESS,
            STORE_AMAZON,
            STORE_MERCADOLIVRE,
            STORE_SHOPEE,
            STORE_TIKTOK,
            get_store_display_name,
        )
        click_stats_map = {
            row.store: row for row in StoreClickStats.objects.all()
        }
        store_quotas = parse_store_daily_quotas()
        enabled_stores = get_enabled_stores()
        window_status = current_publish_window_status()
        offers_published_today_total = daily_publication_count()

        store_metrics = []
        total_clicks_all = 0
        total_orders_all = 0
        for store_key in (STORE_MERCADOLIVRE, STORE_AMAZON, STORE_SHOPEE, STORE_TIKTOK, STORE_ALIEXPRESS):
            store_offers = month_offers.filter(store=store_key)
            store_counts = Counter(store_offers.values_list('status', flat=True))
            store_incoming_aff = set(
                store_offers.exclude(affiliate_url='').values_list('affiliate_url', flat=True)
            )
            store_product_aff = set(
                ProductOffer.objects.filter(store=store_key, discovered_at__gte=month_start)
                .exclude(affiliate_url='')
                .values_list('affiliate_url', flat=True)
            )
            store_deliveries_qs = month_deliveries.filter(
                Q(incoming_offer__store=store_key)
                | Q(incoming_offer__isnull=True, publication__product__store=store_key)
            )
            store_offers_today = store_offers.filter(
                status__in=(IncomingOfferStatus.PUBLISHED, IncomingOfferStatus.UNCERTAIN),
                published_at__date=today,
            ).count()
            click_row = click_stats_map.get(store_key)
            clicks_val = click_row.clicks_month if click_row else 0
            orders_val = click_row.orders_month if click_row else 0
            total_clicks_all += clicks_val
            total_orders_all += orders_val
            store_metrics.append({
                'store': store_key,
                'label': get_store_display_name(store_key),
                'enabled': store_key in enabled_stores,
                'offers_found': store_offers.count(),
                'pending_offers': all_offers.filter(store=store_key, status=IncomingOfferStatus.PENDING).count(),
                'published_offers': store_counts.get(IncomingOfferStatus.PUBLISHED, 0),
                'offers_published_today': store_offers_today,
                'skipped_offers': store_counts.get(IncomingOfferStatus.SKIPPED, 0),
                'affiliates_generated': len(store_incoming_aff | store_product_aff),
                'deliveries_today': store_deliveries_qs.filter(
                    status=PublicationDeliveryStatus.SUCCESS,
                    sent_at__date=today,
                ).count(),
                'deliveries_total': store_deliveries_qs.filter(
                    status=PublicationDeliveryStatus.SUCCESS,
                ).count(),
                'deliveries_failed': store_deliveries_qs.filter(
                    status=PublicationDeliveryStatus.FAILED,
                ).count(),
                'clicks_month': clicks_val,
                'orders_month': orders_val,
                'clicks_synced_at': (
                    click_row.last_synced_at.isoformat()
                    if click_row and click_row.last_synced_at
                    else None
                ),
                'clicks_error': click_row.sync_error if click_row else '',
                'daily_quota': store_quotas.get(store_key),
            })

        site_analysis = compute_site_offer_analysis()
        month_published_qs = all_offers.filter(
            status=IncomingOfferStatus.PUBLISHED,
            published_at__gte=month_start,
        )
        standout_offers = select_standout_offers(
            month_published_qs,
            site_analysis=site_analysis,
            limit=4,
        )

        since_24h = timezone.now() - timedelta(hours=24)
        top_24h_qs = (
            all_offers.filter(
                status=IncomingOfferStatus.PUBLISHED,
                published_at__gte=since_24h,
            )
            .select_related('product')
            .annotate(
                deliveries_count=Count(
                    'deliveries',
                    filter=Q(deliveries__status=PublicationDeliveryStatus.SUCCESS),
                )
            )
            .order_by('-deliveries_count', '-published_at')[:6]
        )
        top_offers_24h = []
        for offer in top_24h_qs:
            prod = offer.product
            price_val = float(prod.price) if prod and prod.price is not None else None
            orig_val = float(prod.original_price) if prod and prod.original_price is not None else None
            discount_pct = 0
            if price_val and orig_val and orig_val > price_val:
                discount_pct = round(((orig_val - price_val) / orig_val) * 100)
            top_offers_24h.append({
                'id': offer.id,
                'title': prod.title if prod else offer.source_link,
                'thumbnail': prod.thumbnail if prod else '',
                'store': offer.store,
                'store_label': get_store_display_name(offer.store),
                'price': price_val,
                'original_price': orig_val,
                'discount_pct': discount_pct,
                'deliveries_count': offer.deliveries_count,
                'affiliate_url': offer.affiliate_url or (prod.affiliate_url if prod else ''),
                'published_at': offer.published_at.isoformat() if offer.published_at else None,
            })

        clicks_per_delivery = (
            round(total_clicks_all / deliveries_success, 2)
            if deliveries_success > 0
            else 0.0
        )

        bait_sent_today = PublicationDelivery.objects.filter(
            is_bait=True,
            status=PublicationDeliveryStatus.SUCCESS,
            sent_at__date=today,
        ).count()
        vip_group_name = getattr(settings, 'AFFILIATE_BOT_VIP_GROUP_NAME', 'Garimpo de Ofertas')
        vip_sent_today = PublicationDelivery.objects.filter(
            Q(tracking_channel='garimpo_vip') | Q(target_group_name__iexact=vip_group_name),
            status=PublicationDeliveryStatus.SUCCESS,
            sent_at__date=today,
        ).count()

        from .models import VipGroupMemberEvent, VipGroupMemberEventType

        vip_group_obj = WhatsAppGroup.objects.filter(name__iexact=vip_group_name).first() if vip_group_name else None
        vip_members_count = vip_group_obj.members_count if vip_group_obj else None
        vip_events_qs = VipGroupMemberEvent.objects.filter(detected_at__gte=month_start)
        vip_total_joins = vip_events_qs.filter(event_type=VipGroupMemberEventType.JOINED).count()
        vip_total_leaves = vip_events_qs.filter(
            event_type__in=(VipGroupMemberEventType.LEFT, VipGroupMemberEventType.REMOVED)
        ).count()
        vip_members_joined_today = vip_events_qs.filter(
            event_type=VipGroupMemberEventType.JOINED,
            detected_at__date=today,
        ).count()
        vip_members_left_today = vip_events_qs.filter(
            event_type__in=(VipGroupMemberEventType.LEFT, VipGroupMemberEventType.REMOVED),
            detected_at__date=today,
        ).count()
        vip_member_events = [
            {
                'id': ev.id,
                'member_label': ev.member_label,
                'event_type': ev.event_type,
                'event_label': ev.get_event_type_display(),
                'reason': ev.reason,
                'detected_at': ev.detected_at.isoformat(),
            }
            for ev in vip_events_qs[:20]
        ]

        recent_deliveries = month_deliveries.select_related('publication__product').order_by('-sent_at')[:20]
        recent_offers = month_offers.select_related('product').order_by('-received_at')[:15]

        # Central de Canais & Escala (Fases 2 e 3)
        import json as _json
        from pathlib import Path as _Path
        from .pinterest_publisher import has_pinterest_api_credentials
        from .youtube_publisher import has_youtube_credentials, is_youtube_shorts_enabled

        today_key = timezone.localdate().isoformat()
        videos_manifest_path = _Path(settings.BASE_DIR) / 'media' / 'videos' / today_key / 'videos_manifest.json'
        pins_manifest_path = _Path(settings.BASE_DIR) / 'media' / 'pins' / today_key / 'pins_manifest.json'
        stories_manifest_path = _Path(settings.BASE_DIR) / 'media' / 'stories' / today_key / 'stories_manifest.json'

        videos_items = []
        if videos_manifest_path.exists():
            try:
                videos_items = _json.loads(videos_manifest_path.read_text(encoding='utf-8')) or []
            except Exception:
                videos_items = []

        pins_items = []
        if pins_manifest_path.exists():
            try:
                pins_items = _json.loads(pins_manifest_path.read_text(encoding='utf-8')) or []
            except Exception:
                pins_items = []

        stories_items = []
        if stories_manifest_path.exists():
            try:
                stories_items = _json.loads(stories_manifest_path.read_text(encoding='utf-8')) or []
            except Exception:
                stories_items = []

        yt_recent_uploads = [
            {
                'offer_id': item.get('offer_id', ''),
                'store': item.get('store', ''),
                'discount_pct': item.get('discount_pct', 0),
                'youtube_video_id': item.get('youtube_video_id', ''),
                'youtube_url': item.get('youtube_url', ''),
                'youtube_uploaded_at': item.get('youtube_uploaded_at', ''),
            }
            for item in videos_items
            if item.get('youtube_video_id')
        ]

        vip_vertical_groups = [
            {
                'name': g.get('name', ''),
                'category_filter': g.get('category_filter', ''),
                'is_vip': bool(g.get('is_vip')),
                'send_authorized': bool(g.get('send_authorized')),
            }
            for g in groups
            if g.get('is_vip') or g.get('category_filter')
        ]

        vitrine_base = (getattr(settings, 'AFFILIATE_BOT_VITRINE_BASE_URL', '') or '').strip().rstrip('/')
        meta_pixel_id = (getattr(settings, 'AFFILIATE_BOT_META_PIXEL_ID', '') or '').strip()
        if not meta_pixel_id.isdigit():
            meta_pixel_id = ''

        growth_channels = {
            'youtube_shorts': {
                'connected': has_youtube_credentials(),
                'enabled': is_youtube_shorts_enabled(),
                'daily_limit': int(getattr(settings, 'YOUTUBE_SHORTS_DAILY_LIMIT', 3)),
                'videos_today': len(videos_items),
                'uploaded_today': len(yt_recent_uploads),
                'recent_uploads': yt_recent_uploads,
            },
            'pinterest': {
                'connected': has_pinterest_api_credentials(),
                'pins_today': len(pins_items),
                'board_id': (getattr(settings, 'PINTEREST_BOARD_ID', '') or os.getenv('PINTEREST_BOARD_ID', '')).strip(),
            },
            'whatsapp_stories': {
                'date': today_key,
                'stories_today': len(stories_items),
                'items': stories_items,
            },
            'vip_micro_verticals': {
                'total_vip_groups': sum(1 for g in groups if g.get('is_vip')),
                'segmented_groups': sum(1 for g in groups if g.get('category_filter')),
                'groups': vip_vertical_groups,
            },
            'phase3': {
                'meta_pixel_id': meta_pixel_id,
                'meta_pixel_active': bool(meta_pixel_id),
                'vip_landing_url': f'{vitrine_base}/vip' if vitrine_base else '',
                'vip_preview_url': f'{vitrine_base}/vip?preview=1' if vitrine_base else '',
                'low_ticket_enabled': bool(getattr(settings, 'AFFILIATE_BOT_LOW_TICKET_ENABLED', False)),
                'low_ticket_title': (getattr(settings, 'AFFILIATE_BOT_LOW_TICKET_TITLE', '') or '').strip(),
                'low_ticket_price': (getattr(settings, 'AFFILIATE_BOT_LOW_TICKET_PRICE', '') or '').strip(),
                'low_ticket_url': (getattr(settings, 'AFFILIATE_BOT_LOW_TICKET_URL', '') or '').strip(),
            },
        }

        meta_ads_payload = self._build_meta_ads_payload()

        from .vip_preferences import load_vip_poll_preferences

        return Response({
            'current_month': {
                'year': month_bounds['year'],
                'month': month_bounds['month'],
                'label': month_bounds['label'],
                'month_name': month_bounds['month_name'],
            },
            'meta_ads': meta_ads_payload,
            'bot_status': {
                'running': self._is_bot_running(),
                'chrome_connected': self._is_chrome_connected(),
                'daily_limit': getattr(settings, 'AFFILIATE_BOT_DAILY_LIMIT', 20),
                'today_sent': today_sent,
                'offers_published_today': offers_published_today_total,
            },
            'telegram_status': telegram_status,
            'window_status': window_status,
            'clicks_summary': {
                'total_clicks': total_clicks_all,
                'total_orders': total_orders_all,
                'clicks_per_delivery': clicks_per_delivery,
            },
            'funnel_summary': {
                'bait_sent_today': bait_sent_today,
                'vip_sent_today': vip_sent_today,
                'vip_daily_limit': getattr(settings, 'AFFILIATE_BOT_VIP_DAILY_LIMIT', 12),
                'vip_group_name': vip_group_name,
                'vip_members_count': vip_members_count,
                'vip_members_joined_today': vip_members_joined_today,
                'vip_members_left_today': vip_members_left_today,
                'vip_total_joins': vip_total_joins,
                'vip_total_leaves': vip_total_leaves,
                'vip_members_updated_at': (
                    vip_group_obj.members_updated_at.isoformat()
                    if vip_group_obj and vip_group_obj.members_updated_at
                    else None
                ),
                'vitrine_url': getattr(settings, 'AFFILIATE_BOT_VITRINE_BASE_URL', ''),
            },
            'vip_member_events': vip_member_events,
            'vip_poll_preferences': load_vip_poll_preferences(),
            'metrics': {
                'total_offers': total_offers,
                'pending_offers': live_pending_offers,
                'published_offers': counts.get(IncomingOfferStatus.PUBLISHED, 0),
                'failed_offers': counts.get(IncomingOfferStatus.FAILED, 0),
                'ignored_offers': counts.get(IncomingOfferStatus.IGNORED, 0),
                'affiliates_generated': affiliates_count,
                'total_deliveries': total_deliveries,
                'deliveries_success': deliveries_success,
                'deliveries_failed': deliveries_failed,
                'deliveries_uncertain': deliveries_uncertain,
            },
            'monthly_history': monthly_history,
            'site_analysis': site_analysis,
            'standout_offers': standout_offers,
            'store_metrics': store_metrics,
            'top_offers_24h': top_offers_24h,
            'groups': {
                'sources': source_groups,
                'destinations': dest_groups,
            },
            'posts_by_group': posts_by_group,
            'growth_channels': growth_channels,
            'recent_deliveries': PublicationDeliverySerializer(recent_deliveries, many=True).data,
            'recent_offers': IncomingAffiliateOfferSerializer(recent_offers, many=True).data,
        })

    @action(detail=False, methods=['get'], url_path='vitrine')
    def vitrine(self, request):
        from .vitrine_sync import build_vitrine_offers_payload

        return Response(build_vitrine_offers_payload(max_age_hours=48))

    @action(detail=False, methods=['post'], url_path='sync-clicks')
    def sync_clicks(self, request):
        from .click_sync import sync_official_click_stats

        try:
            results = sync_official_click_stats()
            return Response({'ok': True, 'results': results})
        except Exception as exc:
            return Response(
                {'ok': False, 'error': str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=['post'], url_path='publish-youtube-shorts')
    def publish_youtube_shorts_action(self, request):
        from pathlib import Path
        from .video_generator import export_daily_short_videos
        from .youtube_publisher import publish_daily_shorts

        try:
            today_key = timezone.localdate().isoformat()
            manifest_path = Path(settings.BASE_DIR) / 'media' / 'videos' / today_key / 'videos_manifest.json'
            if not manifest_path.exists():
                export_daily_short_videos(limit=3)
            limit = request.data.get('limit') if isinstance(request.data, dict) else None
            privacy = request.data.get('privacy') if isinstance(request.data, dict) else None
            result = publish_daily_shorts(
                date_key=today_key,
                limit=int(limit) if limit else None,
                privacy_status=privacy,
            )
            return Response({'ok': True, **result})
        except Exception as exc:
            return Response(
                {'ok': False, 'error': str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=['post'], url_path='export-social-assets')
    def export_social_assets_action(self, request):
        from .pinterest_publisher import export_daily_social_pins, has_pinterest_api_credentials
        from .video_generator import export_daily_short_videos

        try:
            pins_res = export_daily_social_pins(
                limit=6,
                include_stories=True,
                publish_api=has_pinterest_api_credentials(),
            )
            videos_res = export_daily_short_videos(limit=3)
            return Response({
                'ok': True,
                'pins_generated': pins_res.get('generated', 0),
                'videos_generated': videos_res.get('generated', 0),
            })
        except Exception as exc:
            return Response(
                {'ok': False, 'error': str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=['post'], url_path='monthly-revenue')
    def monthly_revenue_action(self, request):
        from decimal import Decimal, InvalidOperation
        from .models import MonthlyDeliverySummary
        from .monthly_stats import format_month_label, get_current_month_bounds

        data = request.data if isinstance(request.data, dict) else {}
        bounds = get_current_month_bounds()
        try:
            year = int(data.get('year') or bounds['year'])
            month = int(data.get('month') or bounds['month'])
            if not (2020 <= year <= 2100 and 1 <= month <= 12):
                raise ValueError('Mês ou ano fora do intervalo válido.')
        except (TypeError, ValueError):
            return Response({'error': 'Informe um mês e ano válidos.'}, status=status.HTTP_400_BAD_REQUEST)

        fields = (
            'revenue_mercadolivre',
            'revenue_amazon',
            'revenue_shopee',
            'revenue_tiktok',
            'revenue_aliexpress',
            'revenue_other',
        )
        parsed = {}
        for field in fields:
            raw = data.get(field, 0)
            if raw in (None, ''):
                parsed[field] = Decimal('0.00')
                continue
            try:
                normalized = str(raw).strip().replace('R$', '').replace(' ', '')
                if ',' in normalized and '.' in normalized:
                    normalized = normalized.replace('.', '').replace(',', '.')
                elif ',' in normalized:
                    normalized = normalized.replace(',', '.')
                val = Decimal(normalized).quantize(Decimal('0.01'))
                if val < 0:
                    return Response(
                        {'error': 'Os valores de comissão não podem ser negativos.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                parsed[field] = val
            except (InvalidOperation, ValueError):
                return Response(
                    {'error': f'Valor inválido em {field}.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        summary, _ = MonthlyDeliverySummary.objects.update_or_create(
            year=year,
            month=month,
            defaults=parsed,
        )
        return Response({
            'ok': True,
            'year': summary.year,
            'month': summary.month,
            'month_label': format_month_label(summary.year, summary.month),
            'revenue_mercadolivre': float(summary.revenue_mercadolivre or 0),
            'revenue_amazon': float(summary.revenue_amazon or 0),
            'revenue_shopee': float(summary.revenue_shopee or 0),
            'revenue_tiktok': float(summary.revenue_tiktok or 0),
            'revenue_aliexpress': float(summary.revenue_aliexpress or 0),
            'revenue_other': float(summary.revenue_other or 0),
            'revenue_total': float(summary.revenue_total or 0),
        })

    def _build_meta_ads_payload(self):
        from datetime import timedelta
        from .models import MetaAdsCampaignMetrics, VipGroupMemberEvent, VipGroupMemberEventType

        row, _ = MetaAdsCampaignMetrics.objects.get_or_create(
            campaign_id='120252638052040444',
            defaults={
                'ad_account_id': '329830964423869',
                'campaign_name': 'Garimpo de Ofertas - Grupo VIP (Tráfego)',
                'status': 'Em análise',
                'budget_total': 49.99,
                'daily_budget': 10.00,
            },
        )
        spent = float(row.amount_spent or 0)
        budget_total = float(row.budget_total or 0)
        remaining = max(0.0, round(budget_total - spent, 2))
        clicks = int(row.link_clicks or 0)
        impressions = int(row.impressions or 0)
        lpv = int(row.landing_page_views or 0)

        cpc = round(spent / clicks, 2) if clicks > 0 else 0.0
        ctr = round((clicks / impressions) * 100.0, 2) if impressions > 0 else 0.0
        cpv = round(spent / lpv, 2) if lpv > 0 else 0.0

        vip_joins_30d = VipGroupMemberEvent.objects.filter(
            event_type=VipGroupMemberEventType.JOINED,
            detected_at__gte=timezone.now() - timedelta(days=30),
        ).count()
        cost_per_vip_join = round(spent / vip_joins_30d, 2) if (spent > 0 and vip_joins_30d > 0) else 0.0

        ad1_clicks = int(row.ad1_clicks or 0)
        ad2_clicks = int(row.ad2_clicks or 0)
        ad1_spent = float(row.ad1_spent or 0)
        ad2_spent = float(row.ad2_spent or 0)
        ad1_cpc = round(ad1_spent / ad1_clicks, 2) if ad1_clicks > 0 else 0.0
        ad2_cpc = round(ad2_spent / ad2_clicks, 2) if ad2_clicks > 0 else 0.0

        winner_ad = ''
        if ad1_clicks > 0 and ad2_clicks > 0:
            if ad1_cpc > 0 and ad2_cpc > 0:
                winner_ad = 'AD01 (Banner)' if ad1_cpc <= ad2_cpc else 'AD02 (Vídeo 9:16)'
            else:
                winner_ad = 'AD01 (Banner)' if ad1_clicks >= ad2_clicks else 'AD02 (Vídeo 9:16)'
        elif ad1_clicks > 0:
            winner_ad = 'AD01 (Banner)'
        elif ad2_clicks > 0:
            winner_ad = 'AD02 (Vídeo 9:16)'

        return {
            'campaign_id': row.campaign_id,
            'ad_account_id': row.ad_account_id,
            'campaign_name': row.campaign_name,
            'status': row.status,
            'budget_total': budget_total,
            'daily_budget': float(row.daily_budget or 0),
            'amount_spent': spent,
            'remaining_balance': remaining,
            'impressions': impressions,
            'reach': int(row.reach or 0),
            'link_clicks': clicks,
            'landing_page_views': lpv,
            'cpc': cpc,
            'ctr': ctr,
            'cost_per_lpv': cpv,
            'vip_joins_30d': vip_joins_30d,
            'cost_per_vip_join': cost_per_vip_join,
            'ad1_clicks': ad1_clicks,
            'ad1_spent': ad1_spent,
            'ad1_cpc': ad1_cpc,
            'ad2_clicks': ad2_clicks,
            'ad2_spent': ad2_spent,
            'ad2_cpc': ad2_cpc,
            'winner_ad': winner_ad,
            'notes': row.notes or '',
            'ads_manager_url': f'https://adsmanager.facebook.com/adsmanager/manage/campaigns?act={row.ad_account_id}',
            'updated_at': row.updated_at.isoformat() if row.updated_at else None,
        }

    @action(detail=False, methods=['post'], url_path='meta-ads-metrics')
    def meta_ads_metrics_action(self, request):
        from decimal import Decimal, InvalidOperation
        from .models import MetaAdsCampaignMetrics

        data = request.data if isinstance(request.data, dict) else {}

        def _parse_dec(key, default=Decimal('0.00')):
            raw = data.get(key)
            if raw in (None, ''):
                return default
            norm = str(raw).strip().replace('R$', '').replace(' ', '')
            if ',' in norm and '.' in norm:
                norm = norm.replace('.', '').replace(',', '.')
            elif ',' in norm:
                norm = norm.replace(',', '.')
            val = Decimal(norm).quantize(Decimal('0.01'))
            if val < 0:
                raise ValueError(f'{key} não pode ser negativo.')
            return val

        def _parse_int(key, default=0):
            raw = data.get(key)
            if raw in (None, ''):
                return default
            val = int(str(raw).strip().replace('.', '').replace(',', ''))
            if val < 0:
                raise ValueError(f'{key} não pode ser negativo.')
            return val

        try:
            row, _ = MetaAdsCampaignMetrics.objects.get_or_create(
                campaign_id='120252638052040444',
                defaults={
                    'ad_account_id': '329830964423869',
                    'campaign_name': 'Garimpo de Ofertas - Grupo VIP (Tráfego)',
                },
            )
            if data.get('status'):
                row.status = str(data['status']).strip()[:32]
            if 'budget_total' in data:
                row.budget_total = _parse_dec('budget_total', row.budget_total)
            if 'daily_budget' in data:
                row.daily_budget = _parse_dec('daily_budget', row.daily_budget)
            if 'amount_spent' in data:
                row.amount_spent = _parse_dec('amount_spent', Decimal('0.00'))
            if 'impressions' in data:
                row.impressions = _parse_int('impressions', 0)
            if 'reach' in data:
                row.reach = _parse_int('reach', 0)
            if 'link_clicks' in data:
                row.link_clicks = _parse_int('link_clicks', 0)
            if 'landing_page_views' in data:
                row.landing_page_views = _parse_int('landing_page_views', 0)
            if 'ad1_clicks' in data:
                row.ad1_clicks = _parse_int('ad1_clicks', 0)
            if 'ad1_spent' in data:
                row.ad1_spent = _parse_dec('ad1_spent', Decimal('0.00'))
            if 'ad2_clicks' in data:
                row.ad2_clicks = _parse_int('ad2_clicks', 0)
            if 'ad2_spent' in data:
                row.ad2_spent = _parse_dec('ad2_spent', Decimal('0.00'))
            if 'notes' in data:
                row.notes = str(data.get('notes') or '').strip()[:255]
            row.save()
        except (InvalidOperation, ValueError) as exc:
            return Response({'error': f'Dados inválidos: {exc}'}, status=status.HTTP_400_BAD_REQUEST)

        return Response({'ok': True, 'meta_ads': self._build_meta_ads_payload()})

    @action(detail=False, methods=['post'], url_path='export-whatsapp-stories')
    def export_whatsapp_stories_action(self, request):
        from .card_generator import export_daily_whatsapp_stories

        try:
            limit = 6
            if isinstance(request.data, dict) and request.data.get('limit'):
                limit = max(1, min(12, int(request.data.get('limit'))))
            result = export_daily_whatsapp_stories(limit=limit)
            return Response({'ok': True, **result})
        except Exception as exc:
            return Response(
                {'ok': False, 'error': str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=['get'], url_path='sales-report')
    def sales_report_action(self, request):
        from datetime import timedelta
        from .click_sync import fetch_unified_sales_report
        from .models import MonthlyDeliverySummary, StoreClickStats
        from .monthly_stats import format_month_label, get_current_month_bounds
        from .product_urls import (
            STORE_AMAZON,
            STORE_MERCADOLIVRE,
            STORE_SHOPEE,
            STORE_TIKTOK,
            get_store_display_name,
        )

        force = str(request.query_params.get('refresh') or '').strip().lower() in ('1', 'true', 'yes')
        try:
            days = max(1, min(90, int(request.query_params.get('days') or 60)))
        except (TypeError, ValueError):
            days = 60

        report = dict(fetch_unified_sales_report(days=days, force_refresh=force))

        # Comissões separadas por loja (mês vigente + total)
        bounds = get_current_month_bounds()
        month_summary = MonthlyDeliverySummary.objects.filter(
            year=bounds['year'],
            month=bounds['month'],
        ).first()
        rev_shopee_month = float(month_summary.revenue_shopee or 0) if month_summary else 0.0
        rev_shopee_api = float(report.get('shopee_commission') or 0)
        rev_shopee = round(max(rev_shopee_month, rev_shopee_api), 2)
        rev_ml_month = float(month_summary.revenue_mercadolivre or 0) if month_summary else 0.0
        rev_ml_live = float(report.get('mercadolivre_commission') or 0)
        rev_ml = round(max(rev_ml_month, rev_ml_live), 2)
        rev_amazon = round(float(month_summary.revenue_amazon or 0) if month_summary else 0.0, 2)
        rev_tiktok = round(float(month_summary.revenue_tiktok or 0) if month_summary else 0.0, 2)
        rev_other = round(
            (float(month_summary.revenue_aliexpress or 0) + float(month_summary.revenue_other or 0))
            if month_summary else 0.0,
            2,
        )
        rev_total_all = round(rev_shopee + rev_ml + rev_amazon + rev_tiktok + rev_other, 2)
        comm_by_store = {
            STORE_SHOPEE: rev_shopee,
            STORE_MERCADOLIVRE: rev_ml,
            STORE_AMAZON: rev_amazon,
            STORE_TIKTOK: rev_tiktok,
        }

        # Resumo oficial de cliques e pedidos por loja (StoreClickStats)
        stats_map = {row.store: row for row in StoreClickStats.objects.all()}
        store_totals = []
        total_clicks_all = 0
        total_orders_all = 0
        panel_urls = {
            STORE_MERCADOLIVRE: 'https://www.mercadolivre.com.br/afiliados/hub#hub',
            STORE_AMAZON: 'https://associados.amazon.com.br/home',
            STORE_SHOPEE: 'https://affiliate.shopee.com.br/report/conversion_report',
            STORE_TIKTOK: 'https://affiliate.tiktok.com/',
        }
        for s_key in (STORE_MERCADOLIVRE, STORE_SHOPEE, STORE_AMAZON, STORE_TIKTOK):
            row = stats_map.get(s_key)
            clicks_val = int(row.clicks_month) if row else 0
            orders_val = int(row.orders_month) if row else 0
            if s_key == STORE_SHOPEE and report.get('total_orders', 0) > orders_val:
                orders_val = int(report['total_orders'])
            total_clicks_all += clicks_val
            total_orders_all += orders_val
            store_totals.append({
                'store': s_key,
                'label': get_store_display_name(s_key),
                'clicks_month': clicks_val,
                'orders_month': orders_val,
                'commission_month': comm_by_store.get(s_key, 0.0),
                'last_synced_at': row.last_synced_at.isoformat() if (row and row.last_synced_at) else None,
                'panel_url': panel_urls.get(s_key, ''),
                'has_item_level_api': s_key == STORE_SHOPEE,
            })

        # Ranking dos produtos mais clicados / mais clicáveis no período
        cutoff = timezone.now() - timedelta(days=days)
        pub_qs = (
            IncomingAffiliateOffer.objects.filter(
                status=IncomingOfferStatus.PUBLISHED,
                product__isnull=False,
                published_at__gte=cutoff,
            )
            .select_related('product', 'publication')
            .annotate(
                deliveries_count=Count(
                    'deliveries',
                    filter=Q(deliveries__status=PublicationDeliveryStatus.SUCCESS),
                )
            )
            .order_by('-published_at', '-id')[:250]
        )

        most_clickable = []
        seen_items = set()
        for offer in pub_qs:
            prod = offer.product
            if not prod:
                continue
            item_key = prod.item_id or f'offer-{offer.id}'
            if item_key in seen_items:
                continue
            seen_items.add(item_key)

            price_val = float(prod.price) if prod.price is not None else 0.0
            orig_val = float(prod.original_price) if prod.original_price is not None else None
            disc = 0
            savings = 0.0
            if orig_val and orig_val > price_val > 0:
                disc = round(((orig_val - price_val) / orig_val) * 100)
                if disc > 95:
                    disc = 0
                    orig_val = None
                else:
                    savings = round(orig_val - price_val, 2)

            pub_clicks = int(getattr(offer.publication, 'clicks_count', 0) or 0) if offer.publication else 0
            aff_clicks = 0
            try:
                aff_clicks = int(getattr(prod.affiliate_entry, 'clicks', 0) or 0)
            except Exception:
                aff_clicks = 0
            tracked_clicks = pub_clicks + aff_clicks
            deliv = int(getattr(offer, 'deliveries_count', 0) or 0)

            # Índice de clicabilidade: prioriza cliques rastreados reais + alcance nos grupos + desconto + faixa impulsiva
            impulse_bonus = 12 if 0 < price_val <= 150 else (6 if price_val <= 300 else 0)
            click_score = round(tracked_clicks * 25 + deliv * 2.2 + disc * 1.1 + impulse_bonus, 1)

            if tracked_clicks > 0:
                badge = f'{tracked_clicks} clique(s) rastreado(s)'
            elif deliv >= 15 and disc >= 40:
                badge = 'Campeão de alcance + desconto'
            elif disc >= 50:
                badge = f'Super desconto (-{disc}%)'
            else:
                badge = f'Enviado em {deliv} grupo(s)'

            store_key = offer.store or prod.store or STORE_MERCADOLIVRE
            most_clickable.append({
                'id': offer.id,
                'title': prod.title,
                'thumbnail': prod.thumbnail or '',
                'store': store_key,
                'store_label': get_store_display_name(store_key),
                'price': round(price_val, 2),
                'original_price': round(orig_val, 2) if orig_val else None,
                'discount_pct': disc,
                'savings_brl': savings,
                'tracked_clicks': tracked_clicks,
                'deliveries_count': deliv,
                'click_score': click_score,
                'badge': badge,
                'affiliate_url': offer.affiliate_url or prod.affiliate_url or prod.product_url,
                'published_at': offer.published_at.isoformat() if offer.published_at else None,
            })

        most_clickable.sort(
            key=lambda x: (x['tracked_clicks'], x['click_score'], x['deliveries_count'], x['discount_pct']),
            reverse=True,
        )

        report['days'] = days
        report['total_clicks_all'] = total_clicks_all
        report['total_orders_all'] = total_orders_all
        report['store_totals'] = store_totals
        report['commissions_summary'] = {
            'year': bounds['year'],
            'month': bounds['month'],
            'month_label': format_month_label(bounds['year'], bounds['month']),
            'shopee': rev_shopee,
            'mercadolivre': rev_ml,
            'amazon': rev_amazon,
            'tiktok': rev_tiktok,
            'other': rev_other,
            'total': rev_total_all,
        }
        report['most_clickable_offers'] = most_clickable[:25]
        return Response(report)

    @action(detail=False, methods=['get'], url_path='pinterest-callback', permission_classes=[])
    def pinterest_oauth_callback(self, request):
        from django.http import HttpResponse
        from .pinterest_publisher import exchange_pinterest_oauth_code

        code = (request.query_params.get('code') or '').strip()
        error = (request.query_params.get('error') or '').strip()
        if error:
            return HttpResponse(f'<h2>Erro na autorização do Pinterest: {error}</h2>', status=400)
        if not code:
            return HttpResponse('<h2>Parâmetro code ausente no callback do Pinterest.</h2>', status=400)

        redirect_uri = request.build_absolute_uri(request.path)
        res = exchange_pinterest_oauth_code(code=code, redirect_uri=redirect_uri)
        if res.get('ok'):
            scope = res.get('data', {}).get('scope', '')
            return HttpResponse(
                f'<h2>✅ Pinterest autorizado e salvo no .env com sucesso!</h2>'
                f'<p>Escopos liberados: <code>{scope}</code></p>'
                f'<p>Você já pode fechar esta aba.</p>'
            )
        return HttpResponse(
            f'<h2>Falha ao trocar o código OAuth do Pinterest</h2><pre>{res.get("error")}</pre>',
            status=400,
        )

    @action(detail=False, methods=['post'], url_path='send-whatsapp-stories')
    def send_whatsapp_stories_action(self, request):
        from .card_generator import send_whatsapp_stories_to_group

        try:
            payload = request.data if isinstance(request.data, dict) else {}
            target_group = (payload.get('target_group') or 'Estudos wilson').strip()
            offer_ids = payload.get('offer_ids')
            if isinstance(offer_ids, str):
                offer_ids = [offer_ids]
            result = send_whatsapp_stories_to_group(
                target_group=target_group,
                offer_ids=offer_ids,
            )
            return Response({'ok': True, **result})
        except Exception as exc:
            return Response(
                {'ok': False, 'error': str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(detail=False, methods=['get'], url_path='deliveries')
    def deliveries(self, request):
        queryset = PublicationDelivery.objects.select_related('publication__product', 'incoming_offer').order_by('-sent_at')
        status_param = request.query_params.get('status')
        group_param = request.query_params.get('group')
        if status_param:
            queryset = queryset.filter(status=status_param)
        if group_param:
            queryset = queryset.filter(target_group_name__icontains=group_param)
        serializer = PublicationDeliverySerializer(queryset[:150], many=True)
        return Response({
            'total': queryset.count(),
            'results': serializer.data,
        })

    @action(detail=False, methods=['get'], url_path='affiliate-links')
    def affiliate_links(self, request):
        offers_with_link = IncomingAffiliateOffer.objects.filter(
            Q(affiliate_url__gt='') | Q(product__affiliate_url__gt='')
        ).select_related('product').order_by('-updated_at')
        
        items = []
        seen_urls = set()
        for offer in offers_with_link[:150]:
            affiliate_url = offer.affiliate_url or (
                offer.product.affiliate_url if offer.product else ''
            )
            if not affiliate_url:
                continue
            seen_urls.add(affiliate_url)
            items.append({
                'id': offer.id,
                'product_title': offer.product.title if offer.product else 'Produto não identificado',
                'item_id': offer.product.item_id if offer.product else '',
                'source_link': offer.source_link,
                'product_url': offer.product.product_url if offer.product else '',
                'affiliate_url': affiliate_url,
                'generated_at': offer.processed_at or offer.updated_at,
                'validation_status': 'Validado no Mercado Livre' if offer.status in (IncomingOfferStatus.PUBLISHED, IncomingOfferStatus.PREPARED) else 'Pendente de validação',
                'is_valid': offer.status in (IncomingOfferStatus.PUBLISHED, IncomingOfferStatus.PREPARED),
                'offer_status': offer.status,
            })
        if len(items) < 150:
            legacy_publications = Publication.objects.filter(
                product__affiliate_url__gt=''
            ).select_related('product').order_by('-created_at')
            for publication in legacy_publications:
                affiliate_url = publication.product.affiliate_url
                if affiliate_url in seen_urls:
                    continue
                seen_urls.add(affiliate_url)
                items.append({
                    'id': f'publication-{publication.id}',
                    'product_title': publication.product.title,
                    'item_id': publication.product.item_id,
                    'source_link': publication.product.product_url,
                    'product_url': publication.product.product_url,
                    'affiliate_url': affiliate_url,
                    'generated_at': publication.published_at or publication.created_at,
                    'validation_status': 'Link oficial salvo no Mercado Livre',
                    'is_valid': True,
                    'offer_status': publication.status,
                })
                if len(items) >= 150:
                    break
        return Response({
            'total': len(items),
            'results': items,
        })

    @action(detail=False, methods=['get', 'put'], url_path='whatsapp-groups')
    def whatsapp_groups(self, request):
        if request.method == 'GET':
            groups = get_whatsapp_groups()
            source_groups = get_source_group_names(groups)
            return Response({
                'groups': groups,
                'source_groups': source_groups,
                'source_group': source_groups[0] if source_groups else '',
                'target_groups': [
                    group['name'] for group in get_destination_groups(groups)
                ],
            })

        payload = request.data.get('groups')
        if not isinstance(payload, list):
            return Response(
                {'error': 'Envie uma lista de grupos no campo groups.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        normalized = []
        seen_jids = set()
        seen_names = set()
        for index, item in enumerate(payload):
            if not isinstance(item, dict):
                return Response(
                    {'error': f'O grupo na posição {index + 1} está inválido.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            name = item.get('name', '').strip() if isinstance(item.get('name'), str) else ''
            jid = item.get('jid', '').strip() if isinstance(item.get('jid'), str) else ''
            role = item.get('role', '')
            if not name or len(name) > 128:
                return Response(
                    {'error': f'Informe um nome válido para o grupo na posição {index + 1}.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if role not in WhatsAppGroupRole.values:
                return Response(
                    {'error': f'Selecione se “{name}” é origem ou destino.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            from .affiliate_watcher import is_blocked_send_group
            if role in (WhatsAppGroupRole.DESTINATION, WhatsAppGroupRole.BOTH) and is_blocked_send_group(name):
                return Response(
                    {'error': f'O grupo “{name}” está bloqueado para envio de ofertas.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if role == WhatsAppGroupRole.DESTINATION and not jid:
                return Response(
                    {'error': f'Informe o JID de destino para o grupo “{name}”.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if jid and not GROUP_JID_PATTERN.fullmatch(jid):
                return Response(
                    {'error': f'O JID de “{name}” deve estar no formato 123456789@g.us.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            normalized_name = name.casefold()
            if normalized_name in seen_names:
                return Response(
                    {'error': f'O nome “{name}” foi cadastrado mais de uma vez.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            seen_names.add(normalized_name)
            if jid in seen_jids:
                return Response(
                    {'error': f'O JID {jid} foi cadastrado mais de uma vez.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if jid:
                seen_jids.add(jid)
            send_authorized = (
                bool(item.get('send_authorized', False))
                if role in (WhatsAppGroupRole.DESTINATION, WhatsAppGroupRole.BOTH)
                else False
            )
            is_vip = (
                bool(item.get('is_vip', False))
                if role in (WhatsAppGroupRole.DESTINATION, WhatsAppGroupRole.BOTH)
                else False
            )
            raw_cat = item.get('category_filter', '')
            category_filter = raw_cat.strip().lower() if isinstance(raw_cat, str) else ''
            if role == WhatsAppGroupRole.SOURCE:
                category_filter = ''
            elif category_filter:
                from apps.catalog.models import CategoryChoices
                if category_filter not in CategoryChoices.values:
                    return Response(
                        {'error': f'Categoria inválida “{category_filter}” para o grupo “{name}”.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            normalized.append({
                'name': name,
                'jid': jid or None,
                'role': role,
                'send_authorized': send_authorized,
                'is_vip': is_vip,
                'category_filter': category_filter,
            })

        with transaction.atomic():
            WhatsAppGroup.objects.all().delete()
            WhatsAppGroupConfiguration.objects.update_or_create(pk=1)
            WhatsAppGroup.objects.bulk_create(
                [WhatsAppGroup(**group) for group in normalized]
            )

        groups = get_whatsapp_groups()
        source_groups = get_source_group_names(groups)
        return Response({
            'groups': groups,
            'source_groups': source_groups,
            'source_group': source_groups[0] if source_groups else '',
            'target_groups': [
                group['name'] for group in get_destination_groups(groups)
            ],
        })

    @action(detail=False, methods=['post'], url_path='generate')
    def generate(self, request):
        """
        Gera um rascunho de publicação formatado com aviso legal e benefícios.
        """
        serializer = GeneratePublicationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product_id = serializer.validated_data['product_id']
        custom_benefit = serializer.validated_data.get('custom_benefit')

        product = get_object_or_404(ProductOffer, pk=product_id)
        msg_text = Publication.generate_message_text(product, custom_benefit)

        publication = Publication.objects.create(
            product=product,
            title="OFERTA DO DIA!",
            message_text=msg_text,
            status=PublicationStatus.PENDING_APPROVAL
        )

        return Response(
            PublicationSerializer(publication).data,
            status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=['post'], url_path='publish')
    def publish(self, request, pk=None):
        """
        Executa o disparo para o grupo de WhatsApp via gateway configurado
        e registra a publicação no histórico oficial.
        """
        publication = self.get_object()

        # Validação mandatória da Seção 2.4 e 4.2
        if not publication.product.affiliate_url:
            return Response(
                {'error': 'A publicação exige um link de afiliado oficial preenchido no produto.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if publication.product.status != ProductStatus.APPROVED:
            return Response(
                {'error': 'O produto associado precisa estar aprovado antes da publicação.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        dispatcher = WhatsAppDispatcherService()
        groups = [
            group for group in get_destination_groups()
            if group.get('jid')
        ]
        if not groups:
            return Response(
                {'error': 'Cadastre ao menos um grupo de destino com JID válido.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        result = dispatcher.send_publication_to_groups(publication, groups)

        if not result.get('success'):
            if result.get('partial'):
                return Response(
                    {
                        'partial': True,
                        'message': result.get('error'),
                        'dispatch': result,
                        'publication': PublicationSerializer(publication).data,
                    },
                    status=207,
                )
            return Response(
                {
                    'error': result.get('error', 'Falha no disparo para o WhatsApp.'),
                    'details': result
                },
                status=status.HTTP_502_BAD_GATEWAY
            )

        return Response({
            'message': result.get('message', 'Oferta publicada com sucesso no canal autorizado.'),
            'dispatch': result,
            'publication': PublicationSerializer(publication).data
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='whatsapp-config')
    def whatsapp_config(self, request):
        """
        Retorna o status atual da configuração do gateway de WhatsApp.
        """
        dispatcher = WhatsAppDispatcherService()
        return Response(dispatcher.get_status(), status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='test-whatsapp')
    def test_whatsapp(self, request):
        """
        Envia mensagem de teste para o grupo configurado.
        """
        destination_groups = [
            group for group in get_destination_groups()
            if group.get('jid')
        ]
        requested_group = request.data.get('group_id')
        if requested_group:
            destination_groups = [
                group for group in destination_groups
                if group['jid'] == requested_group
            ]
        if not destination_groups:
            return Response(
                {'error': 'Cadastre e selecione ao menos um grupo de destino com JID válido.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        custom_text = request.data.get('message')
        dispatcher = WhatsAppDispatcherService()
        result = dispatcher.send_test_message(
            target_group=destination_groups[0]['jid'],
            custom_text=custom_text,
        )

        status_code = status.HTTP_200_OK if result.get('success') else status.HTTP_400_BAD_REQUEST
        return Response(result, status=status_code)

    @action(detail=False, methods=['post'], url_path='dispatch-next')
    def dispatch_next(self, request):
        """
        Encontra a próxima oferta aprovada com link de afiliado e executa o disparo.
        """
        # 1. Procura publicações existentes pendentes de envio
        pending_pub = Publication.objects.filter(
            status=PublicationStatus.PENDING_APPROVAL,
            product__status=ProductStatus.APPROVED
        ).exclude(product__affiliate_url='').first()

        if not pending_pub:
            # 2. Procura produto aprovado com link que ainda não tenha publicação
            candidate_product = ProductOffer.objects.filter(
                status=ProductStatus.APPROVED
            ).exclude(affiliate_url='').filter(
                publications__isnull=True
            ).order_by('-score').first()

            if candidate_product:
                msg_text = Publication.generate_message_text(candidate_product)
                pending_pub = Publication.objects.create(
                    product=candidate_product,
                    title="OFERTA DO DIA!",
                    message_text=msg_text,
                    status=PublicationStatus.PENDING_APPROVAL
                )

        if not pending_pub:
            return Response(
                {
                    'dispatched': False,
                    'message': (
                        'Não há oferta aprovada com link de afiliado na fila. '
                        'Acompanhe o monitor do WhatsApp para registrar novas ofertas.'
                    ),
                },
                status=status.HTTP_200_OK,
            )

        groups = [
            group for group in get_destination_groups()
            if group.get('jid')
        ]
        if not groups:
            return Response(
                {'error': 'Cadastre ao menos um grupo de destino com JID válido.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        dispatcher = WhatsAppDispatcherService()
        result = dispatcher.send_publication_to_groups(pending_pub, groups)

        if not result.get('success'):
            if result.get('partial'):
                return Response(
                    {
                        'partial': True,
                        'message': result.get('error'),
                        'dispatch': result,
                        'publication': PublicationSerializer(pending_pub).data,
                    },
                    status=207,
                )
            return Response(
                {'error': result.get('error', 'Falha ao disparar próxima oferta.'), 'details': result},
                status=status.HTTP_502_BAD_GATEWAY
            )

        return Response({
            'message': 'Próxima oferta disparada com sucesso!',
            'dispatch': result,
            'publication': PublicationSerializer(pending_pub).data
        }, status=status.HTTP_200_OK)
