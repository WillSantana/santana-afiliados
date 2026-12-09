"""
Exportador automático da Vitrine Pública de Ofertas (vitrine/public/ofertas.json).
Mantém apenas ofertas publicadas nas últimas 48 horas (limpeza automática) e permite
integração direta com Vercel / Netlify / GitHub Pages sem banco pago.
"""

import json
import logging
import subprocess
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from .models import IncomingAffiliateOffer, IncomingOfferStatus
from .product_urls import get_store_display_name

logger = logging.getLogger(__name__)


def get_vitrine_json_path():
    project_root = Path(settings.BASE_DIR).parent
    return project_root / 'vitrine' / 'public' / 'ofertas.json'


def build_vitrine_offer_url(offer_id):
    base_url = (getattr(settings, 'AFFILIATE_BOT_VITRINE_BASE_URL', '') or '').strip().rstrip('/')
    if not base_url or not offer_id:
        return ''
    return f'{base_url}/oferta/{offer_id}'


def _serialize_vitrine_offer(offer):
    prod = offer.product
    if not prod:
        return None
    price_val = float(prod.price) if prod.price is not None else 0.0
    orig_val = float(prod.original_price) if prod.original_price is not None else None
    discount_pct = 0
    if orig_val and orig_val > price_val > 0:
        discount_pct = round(((orig_val - price_val) / orig_val) * 100)

    return {
        'id': str(offer.id),
        'item_id': prod.item_id,
        'title': prod.title,
        'price': round(price_val, 2),
        'original_price': round(orig_val, 2) if orig_val else None,
        'discount_pct': discount_pct,
        'coupon': (offer.coupon or '').strip(),
        'store': offer.store or prod.store or 'mercadolivre',
        'store_label': get_store_display_name(offer.store or prod.store),
        'category': prod.category or 'other',
        'thumbnail': prod.thumbnail or '',
        'affiliate_url': offer.affiliate_url or prod.affiliate_url or prod.product_url,
        'published_at': (offer.published_at or timezone.now()).isoformat(),
    }


def build_vitrine_offers_payload(max_age_hours=48, limit=120, extra_offer=None):
    from .monthly_stats import compute_site_offer_analysis, select_standout_offers

    cutoff = timezone.now() - timedelta(hours=max_age_hours)
    base_qs = IncomingAffiliateOffer.objects.filter(
        status=IncomingOfferStatus.PUBLISHED,
        published_at__gte=cutoff,
        product__isnull=False,
    )
    qs = base_qs.select_related('product').order_by('-published_at', '-id')[:limit]

    items = []
    seen_item_ids = set()

    if extra_offer is not None and getattr(extra_offer, 'product', None):
        serialized = _serialize_vitrine_offer(extra_offer)
        if serialized:
            items.append(serialized)
            seen_item_ids.add(serialized['item_id'])

    for offer in qs:
        prod = offer.product
        if not prod or prod.item_id in seen_item_ids:
            continue
        seen_item_ids.add(prod.item_id)
        serialized = _serialize_vitrine_offer(offer)
        if serialized:
            items.append(serialized)

    site_analysis = compute_site_offer_analysis()
    featured_deals = select_standout_offers(
        base_qs,
        site_analysis=site_analysis,
        limit=3,
    )

    vip_single = (getattr(settings, 'AFFILIATE_BOT_VIP_INVITE_LINK', '') or '').strip()
    vip_multi_raw = (getattr(settings, 'AFFILIATE_BOT_VIP_INVITE_LINKS', '') or '').strip()
    vip_links = [u.strip() for u in vip_multi_raw.split('|') if u.strip()]
    if vip_single and vip_single not in vip_links:
        vip_links.insert(0, vip_single)

    meta_pixel_id = (getattr(settings, 'AFFILIATE_BOT_META_PIXEL_ID', '') or '').strip()
    if not meta_pixel_id.isdigit():
        meta_pixel_id = ''

    low_ticket_offer = None
    low_ticket_enabled = bool(getattr(settings, 'AFFILIATE_BOT_LOW_TICKET_ENABLED', False))
    low_ticket_title = (getattr(settings, 'AFFILIATE_BOT_LOW_TICKET_TITLE', '') or '').strip()
    low_ticket_url = (getattr(settings, 'AFFILIATE_BOT_LOW_TICKET_URL', '') or '').strip()
    if low_ticket_enabled and low_ticket_title and low_ticket_url:
        low_ticket_offer = {
            'badge': (getattr(settings, 'AFFILIATE_BOT_LOW_TICKET_BADGE', 'GUIA PRÁTICO') or 'GUIA PRÁTICO').strip(),
            'title': low_ticket_title,
            'description': (getattr(settings, 'AFFILIATE_BOT_LOW_TICKET_DESCRIPTION', '') or '').strip(),
            'price': (getattr(settings, 'AFFILIATE_BOT_LOW_TICKET_PRICE', '') or '').strip(),
            'url': low_ticket_url,
            'cta': (getattr(settings, 'AFFILIATE_BOT_LOW_TICKET_CTA', 'Quero acessar agora →') or 'Quero acessar agora →').strip(),
        }

    return {
        'generated_at': timezone.now().isoformat(),
        'max_age_hours': max_age_hours,
        'vip_group_name': getattr(settings, 'AFFILIATE_BOT_VIP_GROUP_NAME', 'Garimpo de Ofertas'),
        'vip_invite_link': vip_links[0] if vip_links else '',
        'vip_invite_links': vip_links,
        'meta_pixel_id': meta_pixel_id,
        'low_ticket_offer': low_ticket_offer,
        'total': len(items),
        'site_analysis': site_analysis,
        'featured_deals': featured_deals,
        'offers': items,
    }


def _write_vitrine_sitemap(payload, target_dir):
    base_url = (getattr(settings, 'AFFILIATE_BOT_VITRINE_BASE_URL', '') or '').strip().rstrip('/')
    if not base_url:
        return
    static_paths = ['/', '/casa', '/beleza', '/tech', '/moda']
    urls = [f'{base_url}{p}' if p != '/' else f'{base_url}/' for p in static_paths]
    for offer in payload.get('offers') or []:
        oid = str(offer.get('id') or '').strip()
        if oid:
            urls.append(f'{base_url}/oferta/{oid}')
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for u in urls:
        lines.append(f'  <url><loc>{u}</loc></url>')
    lines.append('</urlset>')
    (target_dir / 'sitemap.xml').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def export_vitrine_json(max_age_hours=48, extra_offer=None):
    payload = build_vitrine_offers_payload(max_age_hours=max_age_hours, extra_offer=extra_offer)
    target = get_vitrine_json_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding='utf-8',
        )
        _write_vitrine_sitemap(payload, target.parent)
    except Exception:
        logger.warning('Falha ao gravar vitrine/public/ofertas.json.', exc_info=True)
    return payload


def sync_vitrine_to_github(max_age_hours=48, extra_offer=None):
    """
    Exporta vitrine/public/ofertas.json e, se houver mudanças reais e
    AFFILIATE_BOT_VITRINE_AUTO_PUSH estiver ativo, faz commit e push apenas
    desse arquivo para disparar o redeploy automático na Vercel.
    """
    export_vitrine_json(max_age_hours=max_age_hours, extra_offer=extra_offer)
    auto_push = str(getattr(settings, 'AFFILIATE_BOT_VITRINE_AUTO_PUSH', '') or '').strip().lower() in (
        '1', 'true', 'yes', 'on',
    )
    if not auto_push:
        return False

    repo_root = Path(settings.BASE_DIR).parent
    rel_json = 'vitrine/public/ofertas.json'
    try:
        diff_res = subprocess.run(
            ['git', 'diff', '--quiet', '--', rel_json],
            cwd=str(repo_root),
            capture_output=True,
            timeout=15,
        )
        if diff_res.returncode == 0:
            return False

        subprocess.run(
            ['git', 'add', '--', rel_json],
            cwd=str(repo_root),
            check=True,
            capture_output=True,
            timeout=15,
        )
        subprocess.run(
            ['git', 'commit', '-m', 'chore(vitrine): atualiza ofertas.json automaticamente', '--', rel_json],
            cwd=str(repo_root),
            check=True,
            capture_output=True,
            timeout=20,
        )
        subprocess.run(
            ['git', 'push', 'origin', 'main'],
            cwd=str(repo_root),
            check=True,
            capture_output=True,
            timeout=45,
        )
        logger.info('Vitrine sincronizada com GitHub/Vercel (%s).', rel_json)
        return True
    except Exception as exc:
        logger.warning('Não foi possível sincronizar vitrine/public/ofertas.json com o GitHub: %s', exc)
        return False
