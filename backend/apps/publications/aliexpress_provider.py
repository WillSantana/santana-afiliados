"""
Provedor oficial de automação de ofertas e links de afiliado para o AliExpress
via AliExpress Open Platform (IOP / Affiliates API).
Mantém o mesmo contrato de saída dos provedores do Mercado Livre, Amazon e Shopee
para reutilizar fila, filtro de qualidade, balanceamento por loja/grupo e envio nos canais.
"""

import hashlib
import hmac
import json
import logging
import re
import time
import urllib.parse
import urllib.request
from decimal import Decimal

from django.conf import settings

from .product_urls import (
    STORE_ALIEXPRESS,
    extract_aliexpress_product_id,
    is_aliexpress_url,
    parse_brl_price,
)

logger = logging.getLogger(__name__)

ALIEXPRESS_OPEN_API_GATEWAY = 'https://api-sg.aliexpress.com/sync'
ALIEXPRESS_AFFILIATE_SHORT_RE = re.compile(
    r'https?://(?:s\.click\.aliexpress\.com|a\.aliexpress\.com)/[^\s<>"]+',
    re.IGNORECASE,
)


def has_aliexpress_api_credentials():
    app_key = (getattr(settings, 'AFFILIATE_BOT_ALIEXPRESS_APP_KEY', '') or '').strip()
    app_secret = (getattr(settings, 'AFFILIATE_BOT_ALIEXPRESS_APP_SECRET', '') or '').strip()
    return bool(app_key and app_secret)


def get_aliexpress_tracking_id():
    return (getattr(settings, 'AFFILIATE_BOT_ALIEXPRESS_TRACKING_ID', '') or '').strip() or 'default'


def build_aliexpress_signed_params(method, business_params=None, timestamp_ms=None):
    """
    Assina a requisição seguindo a especificação oficial do AliExpress Open Platform (IOP):
    - Parâmetros ordenados alfabeticamente (excluindo 'sign' e valores None)
    - Concatenação direta key+value sem separadores (com prefixo `method` apenas se começar com '/')
    - HMAC-SHA256 usando app_secret como chave, em hexadecimal MAIÚSCULO
    """
    app_key = (getattr(settings, 'AFFILIATE_BOT_ALIEXPRESS_APP_KEY', '') or '').strip()
    app_secret = (getattr(settings, 'AFFILIATE_BOT_ALIEXPRESS_APP_SECRET', '') or '').strip()
    ts = str(int(timestamp_ms if timestamp_ms is not None else time.time() * 1000))

    params = {
        'app_key': app_key,
        'method': method,
        'sign_method': 'sha256',
        'timestamp': ts,
    }
    for k, v in (business_params or {}).items():
        if v is not None and str(v) != '':
            params[str(k)] = str(v)

    params.pop('sign', None)
    sorted_items = sorted(params.items(), key=lambda kv: kv[0])
    concat = ''.join(f'{k}{v}' for k, v in sorted_items)
    base_string = f'{method}{concat}' if '/' in str(method) else concat

    signature = hmac.new(
        app_secret.encode('utf-8'),
        base_string.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest().upper()
    params['sign'] = signature
    return params


def _call_aliexpress_api(method, business_params=None):
    from .affiliate_watcher import AffiliateAutomationError

    if not has_aliexpress_api_credentials():
        raise AffiliateAutomationError(
            'Credenciais da AliExpress Affiliates API não configuradas '
            '(defina AFFILIATE_BOT_ALIEXPRESS_APP_KEY e AFFILIATE_BOT_ALIEXPRESS_APP_SECRET no .env).'
        )

    signed = build_aliexpress_signed_params(method, business_params=business_params)
    encoded_body = urllib.parse.urlencode(signed).encode('utf-8')
    req = urllib.request.Request(
        ALIEXPRESS_OPEN_API_GATEWAY,
        data=encoded_body,
        headers={'Content-Type': 'application/x-www-form-urlencoded;charset=utf-8'},
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode('utf-8', errors='replace')
    except Exception as exc:
        raise AffiliateAutomationError(f'Falha ao consultar API do AliExpress ({method}): {exc}') from exc

    try:
        parsed = json.loads(raw)
    except Exception as exc:
        raise AffiliateAutomationError(f'Resposta inválida da API do AliExpress ({method}).') from exc

    if 'error_response' in parsed:
        err = parsed['error_response']
        msg = err.get('msg') or err.get('sub_msg') or str(err)
        code = err.get('code') or ''
        raise AffiliateAutomationError(f'API do AliExpress retornou erro [{code}]: {msg}')

    response_key = f'{method.replace(".", "_")}_response'
    payload = parsed.get(response_key)
    if isinstance(payload, dict):
        resp_result = payload.get('resp_result')
        if isinstance(resp_result, dict):
            resp_code = resp_result.get('resp_code')
            if resp_code not in (None, 200, '200'):
                resp_msg = resp_result.get('resp_msg') or f'resp_code={resp_code}'
                raise AffiliateAutomationError(f'AliExpress {method} retornou: {resp_msg}')
            return resp_result.get('result') or {}
        return payload
    return parsed


def _resolve_aliexpress_shortlink_http(source_link):
    req = urllib.request.Request(
        source_link,
        headers={
            'User-Agent': (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36'
            )
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.geturl() or source_link
    except Exception:
        return source_link


def _parse_aliexpress_rating(raw_evaluate_rate):
    """Converte evaluate_rate (ex.: '96.5%' ou '4.8') para escala 0.0–5.0."""
    if not raw_evaluate_rate:
        return None
    text = str(raw_evaluate_rate).strip()
    try:
        if text.endswith('%'):
            pct = float(text.rstrip('%').replace(',', '.'))
            if 0 < pct <= 100:
                return round((pct / 100.0) * 5.0, 2)
        val = float(text.replace(',', '.'))
        if 0 < val <= 5.0:
            return round(val, 2)
        if 5.0 < val <= 100.0:
            return round((val / 100.0) * 5.0, 2)
    except ValueError:
        return None
    return None


def _parse_aliexpress_product_node(node, fallback_product_id=''):
    prod_id = str(node.get('product_id') or fallback_product_id or '').strip()
    title = (node.get('product_title') or '').strip()
    price = parse_brl_price(
        str(node.get('target_sale_price') or node.get('target_app_sale_price') or node.get('sale_price') or '')
    )
    if not prod_id or not title or price is None:
        return None

    original_price = parse_brl_price(
        str(node.get('target_original_price') or node.get('original_price') or '')
    )
    if original_price is not None and original_price <= price:
        original_price = None

    if original_price is None and node.get('discount'):
        try:
            pct = float(str(node['discount']).replace('%', '').strip())
            if 0 < pct < 95:
                original_price = (price / Decimal(str(1.0 - pct / 100.0))).quantize(Decimal('0.01'))
        except Exception:
            original_price = None

    thumbnail = str(node.get('product_main_image_url') or '').strip()
    if thumbnail.startswith('//'):
        thumbnail = f'https:{thumbnail}'
    if not thumbnail.startswith(('https://', 'http://')):
        thumbnail = ''

    product_url = f'https://pt.aliexpress.com/item/{prod_id}.html'
    rating = _parse_aliexpress_rating(node.get('evaluate_rate'))

    return {
        'item_id': f'ALI{prod_id}',
        'title': title[:255],
        'price': price,
        'original_price': original_price,
        'product_url': product_url,
        'thumbnail': thumbnail,
        'rating': rating,
        'store': STORE_ALIEXPRESS,
        'preset_affiliate_url': (node.get('promotion_link') or '').strip(),
    }


def resolve_aliexpress_product_page(browser, source_link, original_message=''):
    """
    Resolve um link do AliExpress (curto ou direto) consultando
    `aliexpress.affiliate.productdetail.get` em BRL / PT-BR.
    """
    from .affiliate_watcher import AffiliateAutomationError

    resolved_url = _resolve_aliexpress_shortlink_http(source_link)
    prod_id = (
        extract_aliexpress_product_id(resolved_url)
        or extract_aliexpress_product_id(source_link)
    )
    if not prod_id:
        raise AffiliateAutomationError(
            f'Não foi possível identificar o product_id da oferta AliExpress ({resolved_url[:100]}).'
        )

    result = _call_aliexpress_api(
        'aliexpress.affiliate.productdetail.get',
        {
            'product_ids': prod_id,
            'target_currency': 'BRL',
            'target_language': 'PT',
            'country': 'BR',
            'tracking_id': get_aliexpress_tracking_id(),
            'fields': (
                'commission_rate,sale_price,target_sale_price,target_original_price,'
                'target_app_sale_price,discount,evaluate_rate,lastest_volume,'
                'product_title,product_main_image_url,product_detail_url,promotion_link'
            ),
        },
    )
    products_wrapper = result.get('products') or {}
    products = products_wrapper.get('product') if isinstance(products_wrapper, dict) else products_wrapper
    if not isinstance(products, list) or not products:
        raise AffiliateAutomationError(
            f'Produto AliExpress {prod_id} não encontrado na AliExpress Affiliates API.'
        )

    parsed = _parse_aliexpress_product_node(products[0], fallback_product_id=prod_id)
    if not parsed:
        raise AffiliateAutomationError('Dados incompletos retornados pela API do AliExpress.')
    return parsed


def generate_aliexpress_affiliate_link(browser, product_url, tracking_id=None):
    """
    Gera o link oficial de afiliado do AliExpress via `aliexpress.affiliate.link.generate`.
    """
    from .affiliate_watcher import AffiliateAutomationError

    tid = (tracking_id or get_aliexpress_tracking_id()).strip()
    result = _call_aliexpress_api(
        'aliexpress.affiliate.link.generate',
        {
            'promotion_link_type': '0',
            'source_values': product_url,
            'tracking_id': tid,
        },
    )
    links_wrapper = result.get('promotion_links') or {}
    links = links_wrapper.get('promotion_link') if isinstance(links_wrapper, dict) else links_wrapper
    if isinstance(links, list) and links:
        promo_link = (links[0].get('promotion_link') or '').strip()
        if promo_link and is_aliexpress_url(promo_link):
            return promo_link

    raise AffiliateAutomationError(
        'A API do AliExpress não retornou um promotion_link válido.'
    )


def validate_aliexpress_affiliate_link(browser, affiliate_url, expected_item_id):
    from .affiliate_watcher import AffiliateAutomationError

    if not affiliate_url or not is_aliexpress_url(affiliate_url):
        raise AffiliateAutomationError('O link gerado não é um link válido do AliExpress.')
    if not (
        ALIEXPRESS_AFFILIATE_SHORT_RE.match(affiliate_url)
        or 'aff_fcid=' in affiliate_url
        or 'aff_short_key=' in affiliate_url
    ):
        raise AffiliateAutomationError(
            'O link do AliExpress não está no formato oficial de afiliado (s.click.aliexpress.com / a.aliexpress.com).'
        )
    return True


def enqueue_aliexpress_high_commission_offers(
    max_new=5,
    min_discount_pct=25,
    min_price=25.0,
    max_price=400.0,
    min_orders=50,
    keywords='eletronicos,casa,cozinha,ferramentas,beleza',
):
    """
    Garimpo proativo via AliExpress Affiliates API (`aliexpress.affiliate.product.query`,
    incluso no Standard API for Publishers). Consulta produtos mais vendidos em BRL/BR
    e injeta na fila IncomingAffiliateOffer como PENDING sem depender de Selenium.
    """
    if not has_aliexpress_api_credentials():
        return []

    from django.utils import timezone
    from .affiliate_watcher import is_recently_published_product
    from .models import IncomingAffiliateOffer, IncomingOfferStatus

    result = _call_aliexpress_api(
        'aliexpress.affiliate.product.query',
        {
            'keywords': keywords,
            'target_currency': 'BRL',
            'target_language': 'PT',
            'ship_to_country': 'BR',
            'sort': 'LAST_VOLUME_DESC',
            'page_no': '1',
            'page_size': '35',
            'tracking_id': get_aliexpress_tracking_id(),
            'fields': (
                'commission_rate,sale_price,target_sale_price,target_original_price,'
                'discount,evaluate_rate,lastest_volume,product_title,product_main_image_url,'
                'product_detail_url,promotion_link'
            ),
        },
    )
    products_wrapper = result.get('products') or {}
    products = products_wrapper.get('product') if isinstance(products_wrapper, dict) else products_wrapper
    if not isinstance(products, list) or not products:
        return []

    enqueued = []
    for node in products:
        if len(enqueued) >= max_new:
            break
        try:
            parsed = _parse_aliexpress_product_node(node)
            if not parsed:
                continue

            price_f = float(parsed['price'])
            if not (min_price <= price_f <= max_price):
                continue

            discount_pct = 0.0
            if parsed['original_price'] and parsed['original_price'] > parsed['price']:
                discount_pct = float(
                    ((parsed['original_price'] - parsed['price']) / parsed['original_price']) * 100
                )
            elif node.get('discount'):
                try:
                    discount_pct = float(str(node['discount']).replace('%', '').strip())
                except ValueError:
                    discount_pct = 0.0

            if discount_pct < min_discount_pct:
                continue

            orders = int(node.get('lastest_volume') or 0)
            if orders < min_orders:
                continue

            product_url = parsed['product_url']
            if IncomingAffiliateOffer.objects.filter(source_link=product_url).exists():
                continue
            recently_pub, _ = is_recently_published_product(parsed['item_id'], title=parsed['title'])
            if recently_pub:
                continue

            comm_str = str(node.get('commission_rate') or '').strip()
            rating_str = f'{parsed["rating"]:.1f}★' if parsed['rating'] else ''
            meta_parts = [p for p in (f'Comissão {comm_str}' if comm_str else '', f'{orders} pedidos', rating_str) if p]
            meta_prefix = f'[{" | ".join(meta_parts)}] ' if meta_parts else ''

            offer = IncomingAffiliateOffer.objects.create(
                source_link=product_url,
                source_group='AliExpress Ofertas (API)',
                store=STORE_ALIEXPRESS,
                original_message=f'{meta_prefix}{parsed["title"]}',
                status=IncomingOfferStatus.PENDING,
                received_at=timezone.now(),
            )
            enqueued.append({
                'id': offer.id,
                'title': parsed['title'],
                'price': price_f,
                'discount_pct': int(round(discount_pct)),
                'orders': orders,
            })
        except Exception:
            logger.debug('Ignorando item AliExpress API por erro de parsing.', exc_info=True)
            continue

    if enqueued:
        logger.info('AliExpress (API): %s nova(s) oferta(s) adicionada(s) à fila.', len(enqueued))
    return enqueued
