"""
Exportador e publicador automático de Pins verticais (Pinterest API v5 + Stories).
Gera criativos 1000x1500 (Pinterest) e 1080x1920 (Stories) a partir das melhores ofertas
da vitrine com link direto para /oferta/<id> e /vip.
"""

import json
import logging
import os
import urllib.error
import urllib.request
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from .card_generator import generate_vertical_pin_image
from .vitrine_sync import build_vitrine_offer_url, build_vitrine_offers_payload

logger = logging.getLogger(__name__)

PINTEREST_API_URL = 'https://api.pinterest.com/v5/pins'
PINTEREST_OAUTH_TOKEN_URL = 'https://api.pinterest.com/v5/oauth/token'


def _upsert_env_vars(updates: dict):
    """Atualiza ou adiciona chaves no arquivo .env na raiz do projeto e no os.environ."""
    env_path = Path(settings.BASE_DIR).parent / '.env'
    lines = env_path.read_text(encoding='utf-8').splitlines() if env_path.exists() else []
    remaining = {k: str(v) for k, v in updates.items() if v is not None}
    new_lines = []
    for line in lines:
        stripped = line.strip()
        replaced = False
        for key in list(remaining.keys()):
            if stripped.startswith(f'{key}='):
                new_lines.append(f'{key}={remaining.pop(key)}')
                replaced = True
                break
        if not replaced:
            new_lines.append(line)
    for key, val in remaining.items():
        new_lines.append(f'{key}={val}')
    env_path.write_text('\n'.join(new_lines) + '\n', encoding='utf-8')
    for k, v in updates.items():
        if v is not None:
            os.environ[k] = str(v)


def exchange_pinterest_oauth_code(code: str, redirect_uri: str):
    """Troca o authorization code OAuth por access_token + refresh_token e salva no .env."""
    import base64
    import urllib.parse

    app_id = (os.getenv('PINTEREST_APP_ID') or '1652555').strip()
    app_secret = (os.getenv('PINTEREST_APP_SECRET') or '').strip()
    if not app_id or not app_secret:
        return {'ok': False, 'error': 'PINTEREST_APP_ID / PINTEREST_APP_SECRET não configurados no .env.'}

    basic = base64.b64encode(f'{app_id}:{app_secret}'.encode('utf-8')).decode('ascii')
    body = urllib.parse.urlencode({
        'grant_type': 'authorization_code',
        'code': code.strip(),
        'redirect_uri': redirect_uri.strip(),
    }).encode('utf-8')
    req = urllib.request.Request(
        PINTEREST_OAUTH_TOKEN_URL,
        data=body,
        headers={
            'Authorization': f'Basic {basic}',
            'Content-Type': 'application/x-www-form-urlencoded',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode('utf-8', errors='replace'))
        access_token = (data.get('access_token') or '').strip()
        refresh_token = (data.get('refresh_token') or '').strip()
        if access_token:
            updates = {'PINTEREST_ACCESS_TOKEN': access_token}
            if refresh_token:
                updates['PINTEREST_REFRESH_TOKEN'] = refresh_token
            _upsert_env_vars(updates)
        return {'ok': bool(access_token), 'data': data}
    except Exception as exc:
        err_body = ''
        if hasattr(exc, 'read'):
            try:
                err_body = exc.read().decode('utf-8', errors='replace')
            except Exception:
                pass
        logger.warning('Falha ao trocar code OAuth do Pinterest: %s %s', exc, err_body)
        return {'ok': False, 'error': f'{exc} {err_body}'.strip()}


def refresh_pinterest_access_token():
    """Renova o PINTEREST_ACCESS_TOKEN automaticamente usando PINTEREST_REFRESH_TOKEN."""
    import base64
    import urllib.parse

    app_id = (os.getenv('PINTEREST_APP_ID') or '1652555').strip()
    app_secret = (os.getenv('PINTEREST_APP_SECRET') or '').strip()
    refresh_token = (os.getenv('PINTEREST_REFRESH_TOKEN') or '').strip()
    if not app_id or not app_secret or not refresh_token:
        return None

    basic = base64.b64encode(f'{app_id}:{app_secret}'.encode('utf-8')).decode('ascii')
    body = urllib.parse.urlencode({
        'grant_type': 'refresh_token',
        'refresh_token': refresh_token,
    }).encode('utf-8')
    req = urllib.request.Request(
        PINTEREST_OAUTH_TOKEN_URL,
        data=body,
        headers={
            'Authorization': f'Basic {basic}',
            'Content-Type': 'application/x-www-form-urlencoded',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode('utf-8', errors='replace'))
        new_token = (data.get('access_token') or '').strip()
        if new_token:
            updates = {'PINTEREST_ACCESS_TOKEN': new_token}
            if data.get('refresh_token'):
                updates['PINTEREST_REFRESH_TOKEN'] = data['refresh_token'].strip()
            _upsert_env_vars(updates)
            return new_token
    except Exception as exc:
        logger.warning('Falha ao renovar token do Pinterest: %s', exc)
    return None


def has_pinterest_api_credentials():
    token = (os.getenv('PINTEREST_ACCESS_TOKEN') or '').strip()
    board_id = (os.getenv('PINTEREST_BOARD_ID') or '').strip()
    return bool(token and board_id)


def publish_pin_via_api(title, description, link, image_url, board_id=None, access_token=None):
    """
    Publica um Pin oficialmente via Pinterest API v5 (sem Selenium),
    com renovação automática do token via refresh_token se receber HTTP 401.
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

    def _do_post(tok):
        req = urllib.request.Request(
            PINTEREST_API_URL,
            data=json.dumps(payload).encode('utf-8'),
            headers={
                'Authorization': f'Bearer {tok}',
                'Content-Type': 'application/json',
            },
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode('utf-8', errors='replace'))

    try:
        data = _do_post(token)
        return {'ok': True, 'pin_id': data.get('id'), 'data': data}
    except urllib.error.HTTPError as exc:
        if exc.code == 401 and not access_token:
            refreshed = refresh_pinterest_access_token()
            if refreshed:
                try:
                    data = _do_post(refreshed)
                    return {'ok': True, 'pin_id': data.get('id'), 'data': data}
                except Exception as exc2:
                    return {'ok': False, 'error': str(exc2)}
        err_body = ''
        try:
            err_body = exc.read().decode('utf-8', errors='replace')
        except Exception:
            pass
        logger.warning('Falha ao publicar Pin na Pinterest API v5: %s %s', exc, err_body)
        return {'ok': False, 'error': f'{exc} {err_body}'.strip()}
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
