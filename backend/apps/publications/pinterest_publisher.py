"""
Exportador e publicador automático de Pins verticais (Pinterest API v5 + Stories).
Gera criativos 1000x1500 (Pinterest) e 1080x1920 (Stories) a partir das melhores ofertas
da vitrine com link direto para /oferta/<id> e /vip.
"""

import json
import logging
import os
import urllib.request
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from .card_generator import generate_vertical_pin_image
from .vitrine_sync import build_vitrine_offer_url, build_vitrine_offers_payload

logger = logging.getLogger(__name__)

PINTEREST_API_URL = 'https://api.pinterest.com/v5/pins'


def has_pinterest_api_credentials():
    token = (os.getenv('PINTEREST_ACCESS_TOKEN') or '').strip()
    board_id = (os.getenv('PINTEREST_BOARD_ID') or '').strip()
    return bool(token and board_id)


def publish_pin_via_api(title, description, link, image_url, board_id=None, access_token=None):
    """
    Publica um Pin oficialmente via Pinterest API v5 (sem Selenium).
    """
    token = (access_token or os.getenv('PINTEREST_ACCESS_TOKEN') or '').strip()
    board = (board_id or os.getenv('PINTEREST_BOARD_ID') or '').strip()
    if not token or not board:
        return {'ok': False, 'error': 'PINTEREST_ACCESS_TOKEN / PINTEREST_BOARD_ID não configurados.'}

    payload = {
        'board_id': board,
        'title': str(title)[:100],
        'description': str(description)[:500],
        'link': str(link),
        'media_source': {
            'source_type': 'image_url',
            'url': str(image_url),
        },
    }
    req = urllib.request.Request(
        PINTEREST_API_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode('utf-8', errors='replace'))
            return {'ok': True, 'pin_id': data.get('id'), 'data': data}
    except Exception as exc:
        logger.warning('Falha ao publicar Pin na Pinterest API v5: %s', exc)
        return {'ok': False, 'error': str(exc)}


def export_daily_social_pins(limit=6, include_stories=True, publish_api=False):
    """
    Seleciona as melhores ofertas ativas da vitrine (priorizando maior desconto e
    categorias de maior comissão) e gera os PNGs verticais + pins_manifest.json.
    """
    payload = build_vitrine_offers_payload(max_age_hours=48, limit=60)
    offers = payload.get('offers') or []
    if not offers:
        return {'generated': 0, 'output_dir': '', 'items': []}

    # Prioriza ofertas com imagem + maior desconto + categorias de maior comissão
    cat_bonus = {'beauty': 15, 'home': 12, 'fashion': 6, 'technology': 4}
    ranked = sorted(
        [o for o in offers if o.get('thumbnail')],
        key=lambda o: (o.get('discount_pct', 0) + cat_bonus.get(o.get('category', 'other'), 0)),
        reverse=True,
    )[:limit]

    today_str = timezone.localdate().isoformat()
    out_dir = Path(settings.BASE_DIR) / 'media' / 'pins' / today_str
    out_dir.mkdir(parents=True, exist_ok=True)
    brand = getattr(settings, 'AFFILIATE_BOT_VIP_GROUP_NAME', 'GARIMPO DE OFERTAS')
    base_url = (getattr(settings, 'AFFILIATE_BOT_VITRINE_BASE_URL', '') or '').strip().rstrip('/')
    vip_url = f'{base_url}/vip' if base_url else payload.get('vip_invite_link', '')

    manifest = []
    for idx, offer in enumerate(ranked, 1):
        offer_url = build_vitrine_offer_url(offer['id']) or offer.get('affiliate_url', '')
        pin_path = generate_vertical_pin_image(
            title=offer['title'],
            price=offer['price'],
            original_price=offer.get('original_price'),
            discount_pct=offer.get('discount_pct', 0),
            store_label=offer.get('store_label', ''),
            thumbnail_url=offer.get('thumbnail', ''),
            coupon=offer.get('coupon', ''),
            brand_name=brand,
            format_type='pinterest',
            output_dir=out_dir,
            filename_prefix=f'{idx:02d}_offer_{offer["id"]}',
        )
        story_path = None
        if include_stories:
            story_path = generate_vertical_pin_image(
                title=offer['title'],
                price=offer['price'],
                original_price=offer.get('original_price'),
                discount_pct=offer.get('discount_pct', 0),
                store_label=offer.get('store_label', ''),
                thumbnail_url=offer.get('thumbnail', ''),
                coupon=offer.get('coupon', ''),
                brand_name=brand,
                format_type='story',
                output_dir=out_dir,
                filename_prefix=f'{idx:02d}_offer_{offer["id"]}',
            )

        disc = offer.get('discount_pct', 0)
        seo_title = (
            f'{disc}% OFF: {offer["title"][:85]}' if disc > 0 else offer['title'][:95]
        )
        description = (
            f'{offer["title"]} em oferta verificada na {offer.get("store_label", "")}. '
            f'Confira o desconto atualizado na vitrine e entre no Grupo VIP: {vip_url} '
            f'#achadinhos #ofertas #promocao #desconto #garimpodeofertas'
        )

        api_result = None
        if publish_api and has_pinterest_api_credentials() and offer.get('thumbnail'):
            api_result = publish_pin_via_api(
                title=seo_title,
                description=description,
                link=offer_url,
                image_url=offer['thumbnail'],
            )

        manifest.append({
            'offer_id': offer['id'],
            'category': offer.get('category', 'other'),
            'store': offer.get('store_label', ''),
            'discount_pct': disc,
            'seo_title': seo_title,
            'description': description,
            'vitrine_url': offer_url,
            'vip_url': vip_url,
            'pinterest_png': pin_path,
            'story_png': story_path,
            'pinterest_api': api_result,
        })

    manifest_path = out_dir / 'pins_manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return {
        'generated': len(manifest),
        'output_dir': str(out_dir),
        'manifest_path': str(manifest_path),
        'items': manifest,
    }
