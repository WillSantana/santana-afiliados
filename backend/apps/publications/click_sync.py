"""
Sincronização de cliques oficiais diretamente dos painéis autenticados
no Chrome dedicado (Mercado Livre Afiliados, Amazon Associados, Shopee e TikTok Shop).
"""

import logging
import re
import time

from django.conf import settings
from django.utils import timezone

from .models import StoreClickStats
from .product_urls import STORE_AMAZON, STORE_MERCADOLIVRE, STORE_SHOPEE, STORE_TIKTOK

logger = logging.getLogger(__name__)

PURE_INT_LINE_RE = re.compile(r'^\d[\d.,]*$')


def _parse_int(raw):
    digits = re.sub(r'[^\d]', '', str(raw or ''))
    return int(digits) if digits else None


def _clean_lines(text):
    return [line.strip() for line in (text or '').splitlines() if line.strip()]


def _extract_value_after_label(lines, labels, after_section=None):
    """
    Procura uma linha exatamente igual a um dos `labels` (case-insensitive)
    e retorna o inteiro puro da linha imediatamente seguinte (ignorando datas como '25Oct').
    Se `after_section` for informado, só considera ocorrências após essa seção.
    """
    start_idx = 0
    if after_section:
        needle = after_section.lower()
        for idx, line in enumerate(lines):
            if needle in line.lower():
                start_idx = idx
                break

    normalized_labels = {lbl.lower().rstrip(':') for lbl in labels}
    for idx in range(start_idx, len(lines) - 1):
        current = lines[idx].lower().rstrip(':').strip()
        if current in normalized_labels:
            next_line = lines[idx + 1].strip()
            if PURE_INT_LINE_RE.fullmatch(next_line):
                return _parse_int(next_line)
    return None


def _extract_clicks_from_text(text, after_section=None):
    lines = _clean_lines(text)
    val = _extract_value_after_label(lines, ('cliques', 'clicks'), after_section=after_section)
    if val is not None:
        return val
    # Fallback para texto inline "Cliques: 56"
    if after_section and after_section.lower() in (text or '').lower():
        pos = (text or '').lower().find(after_section.lower())
        text = text[pos:]
    match = re.search(r'\bcliques?\s*:\s*(\d[\d.,]*)(?!\s*[a-zA-Z])', text or '', re.IGNORECASE)
    if match:
        return _parse_int(match.group(1))
    return None


def _sync_mercadolivre_clicks(browser):
    browser.get('https://www.mercadolivre.com.br/afiliados/hub#hub')
    time.sleep(5)
    text = browser.execute_script('return document.body ? document.body.innerText : ""') or ''
    lines = _clean_lines(text)
    clicks = _extract_clicks_from_text(text, after_section='ir para métricas')
    if clicks is None:
        clicks = _extract_clicks_from_text(text)
    orders = _extract_value_after_label(lines, ('pedidos', 'orders'), after_section='ir para métricas')
    if clicks is None:
        return None, None, 'Não foi possível localizar o contador de cliques no painel do Mercado Livre (confira o login).'
    return clicks, orders, ''


def _sync_amazon_clicks(browser):
    browser.get('https://associados.amazon.com.br/home')
    time.sleep(5)
    text = browser.execute_script('return document.body ? document.body.innerText : ""') or ''
    lines = _clean_lines(text)
    clicks = _extract_clicks_from_text(text, after_section='resumo para este')
    if clicks is None:
        clicks = _extract_clicks_from_text(text, after_section='summary for this')
    orders = _extract_value_after_label(
        lines,
        ('total de produtos pedidos', 'total ordered items'),
        after_section='resumo para este',
    )
    if clicks is None:
        return None, None, 'Não foi possível localizar o contador de cliques na Central de Associados Amazon (confira o login).'
    return clicks, orders, ''


_SALES_REPORT_CACHE = {'ts': 0.0, 'data': None}


def _resolve_origin_label(utm_content, referrer, group_slug_map):
    """
    Traduz `utmContent` (ex: 'garimpodeofertas-findsclub-garimpovip--') + `referrer`
    para um rótulo humano claro de onde a venda aconteceu.
    """
    ref_raw = (referrer or '').strip()
    ref_low = ref_raw.lower()
    if 'whatsapp' in ref_low:
        channel = 'WhatsApp'
    elif 'website' in ref_low or 'web' in ref_low:
        channel = 'Vitrine / Site'
    elif 'youtube' in ref_low:
        channel = 'YouTube Shorts'
    elif 'telegram' in ref_low:
        channel = 'Telegram'
    elif ref_raw:
        channel = ref_raw
    else:
        channel = 'Direto / App'

    parts = [p.strip().lower() for p in str(utm_content or '').split('-')]
    sub2 = parts[1] if len(parts) > 1 else ''
    sub3 = parts[2] if len(parts) > 2 else ''

    if sub2 == 'vipgarimpo':
        group_label = 'Garimpo de Ofertas (VIP)'
    elif sub2 and sub2 in group_slug_map:
        group_label = group_slug_map[sub2]
    elif sub2:
        group_label = sub2
    elif channel == 'Vitrine / Site':
        group_label = 'Vitrine Pública'
    else:
        group_label = 'Sem tag de grupo (link anterior)'

    if sub3 == 'garimpovip' and '(VIP)' not in group_label:
        group_label = f'{group_label} (VIP)'

    return channel, group_label


def fetch_shopee_sales_report(days=60, force_refresh=False):
    """
    Retorna relatório estruturado das vendas reais da Shopee (Open API conversionReport)
    com produto, valor, comissão, status e exatamente onde a venda aconteceu (canal + grupo).
    """
    import datetime
    from collections import defaultdict
    from decimal import Decimal
    from .models import WhatsAppGroup
    from .shopee_provider import (
        _call_shopee_graphql,
        _sanitize_shopee_sub_id,
        has_shopee_open_api_credentials,
    )

    now_mono = time.monotonic()
    if (
        not force_refresh
        and _SALES_REPORT_CACHE['data'] is not None
        and (now_mono - _SALES_REPORT_CACHE['ts']) < 300
    ):
        return _SALES_REPORT_CACHE['data']

    if not has_shopee_open_api_credentials():
        return {
            'total_orders': 0,
            'completed_orders': 0,
            'pending_orders': 0,
            'total_commission': 0.0,
            'by_origin': [],
            'items': [],
            'error': 'Open API da Shopee não configurada.',
        }

    # Mapa slug -> nome amigável dos grupos cadastrados
    group_slug_map = {}
    for g in WhatsAppGroup.objects.all().only('name', 'is_vip'):
        slug = _sanitize_shopee_sub_id(g.name, max_len=26)
        if slug:
            group_slug_map[slug] = f'{g.name} (VIP)' if g.is_vip else g.name

    local_now = timezone.localtime(timezone.now())
    ts_end = int(local_now.timestamp())
    ts_start = int((local_now - datetime.timedelta(days=max(1, int(days)))).timestamp())

    query = (
        f'{{ conversionReport(purchaseTimeStart: {ts_start}, purchaseTimeEnd: {ts_end}, limit: 100) {{ '
        'nodes { conversionId conversionStatus totalCommission netCommission clickTime purchaseTime '
        'utmContent referrer orders { orderStatus items { itemName itemPrice qty itemCommission } } } } }'
    )
    try:
        data = _call_shopee_graphql(query)
        nodes = ((data.get('conversionReport') or {}).get('nodes')) or []
    except Exception as exc:
        logger.warning('Falha ao montar relatório de vendas Shopee: %s', exc)
        return {
            'total_orders': 0,
            'completed_orders': 0,
            'pending_orders': 0,
            'total_commission': 0.0,
            'by_origin': [],
            'items': [],
            'error': str(exc),
        }

    items = []
    origin_agg = defaultdict(lambda: {'origin': '', 'channel': '', 'group': '', 'orders': 0, 'commission': Decimal('0')})
    total_comm = Decimal('0')
    completed_cnt = 0
    pending_cnt = 0

    for n in nodes:
        raw_status = str(n.get('conversionStatus') or '').upper()
        if raw_status in ('INVALID', 'CANCELLED', 'CANCELED'):
            continue

        if raw_status == 'COMPLETED':
            status_label = 'Concluída'
            completed_cnt += 1
        else:
            status_label = 'Pendente'
            pending_cnt += 1

        comm = Decimal(str(n.get('netCommission') or n.get('totalCommission') or '0'))
        total_comm += comm

        channel, group_label = _resolve_origin_label(
            n.get('utmContent'),
            n.get('referrer'),
            group_slug_map,
        )
        origin_key = f'{channel} · {group_label}'
        agg = origin_agg[origin_key]
        agg['origin'] = origin_key
        agg['channel'] = channel
        agg['group'] = group_label
        agg['orders'] += 1
        agg['commission'] += comm

        order_items = []
        order_total_price = Decimal('0')
        for ord_obj in (n.get('orders') or []):
            for it in (ord_obj.get('items') or []):
                name = (it.get('itemName') or '').strip()
                qty = int(it.get('qty') or 1)
                price = Decimal(str(it.get('itemPrice') or '0'))
                order_total_price += price * qty
                if name:
                    order_items.append(f'{qty}x {name}' if qty > 1 else name)

        product_summary = ' + '.join(order_items) if order_items else 'Pedido Shopee'
        pt_ts = int(n.get('purchaseTime') or 0)
        pt_dt = (
            timezone.localtime(datetime.datetime.fromtimestamp(pt_ts, tz=datetime.timezone.utc))
            if pt_ts
            else local_now
        )

        items.append({
            'conversion_id': str(n.get('conversionId') or ''),
            'date': pt_dt.strftime('%d/%m/%Y %H:%M'),
            'timestamp': pt_ts,
            'store': 'Shopee',
            'product_name': product_summary,
            'order_value': float(order_total_price),
            'commission': float(comm.quantize(Decimal('0.01'))),
            'status': status_label,
            'status_raw': raw_status,
            'origin_channel': channel,
            'origin_group': group_label,
            'utm_content': str(n.get('utmContent') or ''),
        })

    items.sort(key=lambda x: x['timestamp'], reverse=True)
    by_origin = sorted(
        [
            {
                'origin': v['origin'],
                'channel': v['channel'],
                'group': v['group'],
                'orders': v['orders'],
                'commission': float(v['commission'].quantize(Decimal('0.01'))),
            }
            for v in origin_agg.values()
        ],
        key=lambda x: (x['orders'], x['commission']),
        reverse=True,
    )

    result = {
        'total_orders': len(items),
        'completed_orders': completed_cnt,
        'pending_orders': pending_cnt,
        'total_commission': float(total_comm.quantize(Decimal('0.01'))),
        'by_origin': by_origin,
        'items': items,
        'updated_at': local_now.strftime('%d/%m/%Y %H:%M'),
        'error': '',
    }
    _SALES_REPORT_CACHE['ts'] = now_mono
    _SALES_REPORT_CACHE['data'] = result
    return result


def _sync_shopee_open_api_month():
    """
    Consulta pedidos e comissões reais do mês atual direto na Open API oficial da Shopee
    (conversionReport), sem depender de login no Chrome.
    Retorna (orders_count, total_commission_float, err_str).
    """
    from decimal import Decimal
    from .models import MonthlyDeliverySummary
    from .shopee_provider import _call_shopee_graphql, has_shopee_open_api_credentials

    if not has_shopee_open_api_credentials():
        return None, None, ''

    local_now = timezone.localtime(timezone.now())
    month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    ts_start = int(month_start.timestamp())
    ts_end = int(local_now.timestamp())

    query = (
        f'{{ conversionReport(purchaseTimeStart: {ts_start}, purchaseTimeEnd: {ts_end}, limit: 100) {{ '
        'nodes { conversionId conversionStatus totalCommission netCommission } } }'
    )
    try:
        data = _call_shopee_graphql(query)
        nodes = ((data.get('conversionReport') or {}).get('nodes')) or []
        valid_nodes = [
            n for n in nodes
            if str(n.get('conversionStatus') or '').upper() not in ('INVALID', 'CANCELLED', 'CANCELED')
        ]
        orders_cnt = len(valid_nodes)
        total_comm = sum(
            Decimal(str(n.get('netCommission') or n.get('totalCommission') or '0'))
            for n in valid_nodes
        )
        # Atualiza automaticamente a receita da Shopee no resumo mensal do painel
        summary, _ = MonthlyDeliverySummary.objects.get_or_create(
            year=local_now.year,
            month=local_now.month,
        )
        if total_comm > 0 and Decimal(str(summary.revenue_shopee or 0)) != total_comm.quantize(Decimal('0.01')):
            summary.revenue_shopee = total_comm.quantize(Decimal('0.01'))
            summary.save(update_fields=['revenue_shopee', 'updated_at'])
        return orders_cnt, float(total_comm), ''
    except Exception as exc:
        logger.warning('Falha ao consultar conversionReport da Open API Shopee: %s', exc)
        return None, None, str(exc)


def _sync_shopee_clicks(browser):
    api_orders, api_comm, api_err = _sync_shopee_open_api_month()
    clicks = None
    orders = api_orders
    try:
        browser.get('https://affiliate.shopee.com.br/dashboard')
        time.sleep(4)
        text = browser.execute_script('return document.body ? document.body.innerText : ""') or ''
        lines = _clean_lines(text)
        clicks = _extract_clicks_from_text(text)
        if orders is None:
            orders = _extract_value_after_label(lines, ('pedido', 'pedidos', 'orders'))
    except Exception:
        pass

    if clicks is None and api_orders is not None:
        # Mantém pedidos/comissões reais da API mesmo quando o navegador não estiver logado na Shopee
        return 0, api_orders, ''
    if clicks is None:
        return None, orders, api_err or 'Não foi possível localizar o contador de cliques no Portal de Afiliados Shopee (confira o login).'
    return clicks, orders, ''


def _sync_tiktok_clicks(browser):
    browser.get('https://affiliate.tiktok.com/')
    time.sleep(4)
    text = browser.execute_script('return document.body ? document.body.innerText : ""') or ''
    clicks = _extract_clicks_from_text(text)
    if clicks is None:
        return None, None, 'Não foi possível localizar o contador de cliques no TikTok Shop Affiliate (confira o login).'
    return clicks, None, ''


def sync_official_click_stats(browser=None, fallback_tab=None, stores=None):
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    owns_browser = browser is None
    if owns_browser:
        debugger_address = getattr(settings, 'AFFILIATE_BOT_CHROME_DEBUGGER_ADDRESS', '127.0.0.1:9222')
        opts = Options()
        opts.debugger_address = debugger_address
        browser = webdriver.Chrome(options=opts)

    original_handle = fallback_tab or browser.current_window_handle
    browser.switch_to.new_window('tab')
    temp_tab = browser.current_window_handle

    handlers = (
        (STORE_MERCADOLIVRE, _sync_mercadolivre_clicks),
        (STORE_AMAZON, _sync_amazon_clicks),
        (STORE_SHOPEE, _sync_shopee_clicks),
        (STORE_TIKTOK, _sync_tiktok_clicks),
    )
    if stores is not None:
        allowed = set(stores)
        handlers = tuple((k, fn) for k, fn in handlers if k in allowed)

    results = {}
    now = timezone.now()
    try:
        for store_key, fn in handlers:
            try:
                clicks, orders, err = fn(browser)
                obj, _ = StoreClickStats.objects.get_or_create(store=store_key)
                if clicks is not None:
                    obj.clicks_month = clicks
                    if orders is not None:
                        obj.orders_month = orders
                    obj.sync_error = ''
                else:
                    obj.sync_error = err[:500]
                obj.last_synced_at = now
                obj.save()
                results[store_key] = {
                    'clicks_month': obj.clicks_month,
                    'orders_month': obj.orders_month,
                    'error': obj.sync_error,
                }
            except Exception as exc:
                logger.exception('Erro ao sincronizar cliques da loja %s.', store_key)
                obj, _ = StoreClickStats.objects.get_or_create(store=store_key)
                obj.sync_error = str(exc)[:500]
                obj.last_synced_at = now
                obj.save()
                results[store_key] = {
                    'clicks_month': obj.clicks_month,
                    'orders_month': obj.orders_month,
                    'error': obj.sync_error,
                }
    finally:
        try:
            if temp_tab in browser.window_handles and len(browser.window_handles) > 1:
                browser.switch_to.window(temp_tab)
                browser.close()
        except Exception:
            pass
        try:
            if original_handle in browser.window_handles:
                browser.switch_to.window(original_handle)
        except Exception:
            pass
    return results
