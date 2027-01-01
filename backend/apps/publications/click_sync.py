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
BRL_AMOUNT_RE = re.compile(r'(?:R\$\s*)?(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}|\d+(?:\.\d{2})?)')


def _parse_int(raw):
    digits = re.sub(r'[^\d]', '', str(raw or ''))
    return int(digits) if digits else None


def _parse_brl_decimal(raw):
    from decimal import Decimal, InvalidOperation
    text = str(raw or '').strip()
    if not text:
        return None
    m = BRL_AMOUNT_RE.search(text)
    if not m:
        return None
    num = m.group(1)
    if ',' in num:
        num = num.replace('.', '').replace(',', '.')
    try:
        val = Decimal(num)
        return val if val >= 0 else None
    except InvalidOperation:
        return None


def _extract_brl_after_label(lines, labels, after_section=None):
    from decimal import Decimal, InvalidOperation
    start_idx = 0
    if after_section:
        needle = after_section.lower()
        for idx, line in enumerate(lines):
            if needle in line.lower():
                start_idx = idx
                break

    normalized_labels = {lbl.lower().rstrip(':') for lbl in labels}
    for idx in range(start_idx, len(lines)):
        current = lines[idx].lower().rstrip(':').strip()
        # Valor na mesma linha ("Ganho estimado: R$ 41,72")
        for lbl in normalized_labels:
            if current.startswith(lbl) and ('r$' in current or re.search(r'\d+,\d{2}', current)):
                val = _parse_brl_decimal(lines[idx][len(lbl):])
                if val is not None:
                    return val
        # Valor nas linhas seguintes (suporta Andes Money do ML: "R$", "41", "72" ou "R$ 41" + "72" ou "R$ 41,72")
        if current in normalized_labels and idx + 1 < len(lines):
            window = [lines[j].strip() for j in range(idx + 1, min(len(lines), idx + 5))]
            # Caso 1: formato padrão com vírgula já na linha seguinte ("R$ 41,72" ou "41,72")
            if window and ('r$' in window[0].lower() or ',' in window[0]):
                if ',' in window[0]:
                    val = _parse_brl_decimal(window[0])
                    if val is not None:
                        return val
            # Caso 2: Andes Money sobrescrito do Mercado Livre ("R$", "41", "72" ou "R$ 41", "72" ou "R$", "41", ",", "72")
            joined = ' '.join(window)
            m_ml = re.match(
                r'^(?:R\$\s*)?(\d{1,3}(?:\.\d{3})*|\d+)(?:\s*,\s*|\s+)(\d{2})(?!\d)',
                joined,
                re.IGNORECASE,
            )
            if m_ml and ('r$' in joined.lower() or window[0].lower() == 'r$'):
                reais = m_ml.group(1).replace('.', '')
                centavos = m_ml.group(2)
                try:
                    return Decimal(f'{reais}.{centavos}')
                except InvalidOperation:
                    pass
            # Caso 3: valor inteiro em R$ sem centavos ("R$ 41" ou "R$" + "41")
            m_int = re.match(r'^R\$\s*(\d{1,3}(?:\.\d{3})*|\d+)\b', joined, re.IGNORECASE)
            if m_int:
                reais = m_int.group(1).replace('.', '')
                try:
                    return Decimal(f'{reais}.00')
                except InvalidOperation:
                    pass
    return None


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
    from .models import MonthlyDeliverySummary
    local_now = timezone.localtime(timezone.now())
    try:
        ml_report = fetch_mercadolivre_sales_report(force_refresh=True, browser=browser)
        clicks = ml_report.get('clicks_month')
        orders = ml_report.get('orders_month')
        if clicks is not None:
            return clicks, orders, ''
    except Exception as exc:
        logger.warning('Fallback para /afiliados/hub ao sincronizar ML: %s', exc)

    browser.get('https://www.mercadolivre.com.br/afiliados/hub#hub')
    time.sleep(5)
    text = browser.execute_script('return document.body ? document.body.innerText : ""') or ''
    lines = _clean_lines(text)
    clicks = _extract_clicks_from_text(text, after_section='ir para métricas')
    if clicks is None:
        clicks = _extract_clicks_from_text(text)
    orders = _extract_value_after_label(lines, ('pedidos', 'orders'), after_section='ir para métricas')

    ml_comm_labels = (
        'ganho estimado',
        'ganhos estimados',
        'comissões estimadas',
        'comissão estimada',
        'comissões',
        'comissão',
        'ganhos',
        'ganho',
        'receita estimada',
        'estimated earnings',
        'earnings',
        'commission',
    )
    ml_comm = _extract_brl_after_label(lines, ml_comm_labels, after_section='ir para métricas')
    if ml_comm is None:
        ml_comm = _extract_brl_after_label(lines, ml_comm_labels)
    if ml_comm is not None:
        summary, _ = MonthlyDeliverySummary.objects.get_or_create(
            year=local_now.year,
            month=local_now.month,
        )
        summary.revenue_mercadolivre = ml_comm.quantize(summary.revenue_mercadolivre.__class__('0.01')) if hasattr(summary.revenue_mercadolivre, '__class__') else ml_comm
        summary.save(update_fields=['revenue_mercadolivre', 'updated_at'])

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


ML_MONTH_ABBR = {
    'jan': 1, 'fev': 2, 'mar': 3, 'abr': 4, 'mai': 5, 'jun': 6,
    'jul': 7, 'ago': 8, 'set': 9, 'out': 10, 'nov': 11, 'dez': 12,
}
ML_DATE_LINE_RE = re.compile(r'^(\d{1,2})/([a-zç]{3})$', re.IGNORECASE)
ML_ORDER_LINE_RE = re.compile(r'^#(\d{6,})$')


def _ml_sales_cache_path():
    import os
    base = getattr(settings, 'MEDIA_ROOT', None) or os.path.join(settings.BASE_DIR, 'media')
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, 'ml_sales_cache.json')


def _load_ml_sales_cache():
    import json
    import os
    path = _ml_sales_cache_path()
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return None


def _save_ml_sales_cache(payload):
    import json
    path = _ml_sales_cache_path()
    try:
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
    except Exception as exc:
        logger.warning('Falha ao salvar cache de vendas do Mercado Livre: %s', exc)


def _extract_ml_metric_int(lines, header_label):
    needle = header_label.lower()
    for idx, line in enumerate(lines):
        if line.lower().strip() == needle:
            for j in range(idx + 1, min(len(lines), idx + 5)):
                if PURE_INT_LINE_RE.fullmatch(lines[j].strip()):
                    return _parse_int(lines[j])
    return None


def _extract_ml_metric_brl(lines, header_label):
    from decimal import Decimal, InvalidOperation
    needle = header_label.lower()
    for idx, line in enumerate(lines):
        if line.lower().strip() == needle:
            # Procura "R$" nas próximas 5 linhas
            for j in range(idx + 1, min(len(lines), idx + 6)):
                if 'r$' in lines[j].lower():
                    joined = ' '.join(lines[j:min(len(lines), j + 5)])
                    m = re.match(
                        r'^R\$\s*(\d{1,3}(?:\.\d{3})*|\d+)(?:\s*,\s*(\d{2}))?',
                        joined,
                        re.IGNORECASE,
                    )
                    if m:
                        reais = m.group(1).replace('.', '')
                        cent = m.group(2) or '00'
                        try:
                            return Decimal(f'{reais}.{cent}')
                        except InvalidOperation:
                            pass
    return None


def _extract_brl_sequence(lines, start_idx, end_idx):
    """Encontra todas as ocorrências de R$ ... dentro de lines[start_idx:end_idx]."""
    from decimal import Decimal, InvalidOperation
    found = []
    i = start_idx
    while i < end_idx:
        if lines[i].strip().lower().startswith('r$'):
            joined = ' '.join(lines[i:min(end_idx, i + 5)])
            m = re.match(
                r'^R\$\s*(\d{1,3}(?:\.\d{3})*|\d+)(?:\s*,\s*(\d{2}))?',
                joined,
                re.IGNORECASE,
            )
            if m:
                reais = m.group(1).replace('.', '')
                cent = m.group(2) or '00'
                try:
                    found.append(Decimal(f'{reais}.{cent}'))
                except InvalidOperation:
                    pass
                i += 2
                continue
        i += 1
    return found


def _match_ml_product_origin(product_name, sale_type, recent_deliveries):
    """
    Tenta cruzar o produto vendido no Mercado Livre com envios recentes nos grupos
    (WhatsApp/Telegram) para identificar onde a venda aconteceu.
    """
    sale_low = (sale_type or '').lower()
    if 'indireta' in sale_low:
        return 'Mercado Livre', 'Venda indireta (outro item no carrinho)'

    stop = {'para', 'com', 'sem', 'kit', 'preto', 'branco', 'azul', 'masculina', 'masculino', 'feminina', 'feminino'}
    words = [
        w for w in re.findall(r'[a-z0-9]{3,}', (product_name or '').lower())
        if w not in stop
    ]
    if words and recent_deliveries:
        best_score = 0
        best_match = None
        for d_title, d_channel, d_group in recent_deliveries:
            hits = sum(1 for w in words[:8] if w in d_title)
            if hits > best_score:
                best_score = hits
                best_match = (d_channel, d_group)
        if best_match and best_score >= max(2, min(3, len(words) // 2)):
            return best_match

    return 'Mercado Livre', 'Link direto / Afiliado'


def _parse_ml_dashboard_sales(text, ref_now):
    import datetime
    from decimal import Decimal
    from .models import PublicationDelivery, PublicationDeliveryStatus

    lines = _clean_lines(text)
    clicks_month = _extract_ml_metric_int(lines, 'Cliques totais')
    orders_month = _extract_ml_metric_int(lines, 'Ordens estimadas')
    comm_month = _extract_ml_metric_brl(lines, 'Ganho estimado')

    # Carrega envios recentes do Mercado Livre para cruzar origem por grupo
    cutoff = ref_now - datetime.timedelta(days=45)
    recent_deliveries = []
    try:
        deliv_qs = (
            PublicationDelivery.objects.filter(
                status=PublicationDeliveryStatus.SUCCESS,
                sent_at__gte=cutoff,
                incoming_offer__store=STORE_MERCADOLIVRE,
            )
            .select_related('incoming_offer__product', 'group')
            .order_by('-sent_at')[:300]
        )
        for d in deliv_qs:
            title = (getattr(getattr(d.incoming_offer, 'product', None), 'title', '') or '').lower()
            gname = getattr(d.group, 'name', '') or ''
            if title and gname:
                ch = 'Telegram' if '[telegram]' in gname.lower() else 'WhatsApp'
                recent_deliveries.append((title, ch, gname))
    except Exception:
        pass

    # Localiza cada bloco de venda (data dd/mmm + #order_id)
    block_starts = []
    for i in range(len(lines) - 1):
        if ML_DATE_LINE_RE.fullmatch(lines[i]) and ML_ORDER_LINE_RE.fullmatch(lines[i + 1]):
            block_starts.append(i)

    items = []
    for idx_b, start in enumerate(block_starts):
        end = block_starts[idx_b + 1] if idx_b + 1 < len(block_starts) else min(len(lines), start + 18)
        # Interrompe ao encontrar rodapé
        for k in range(start, end):
            if lines[k].lower() in ('anterior', 'seguinte', 'mais informações'):
                end = k
                break

        m_date = ML_DATE_LINE_RE.fullmatch(lines[start])
        day_num = int(m_date.group(1))
        mon_num = ML_MONTH_ABBR.get(m_date.group(2).lower(), ref_now.month)
        yr_num = ref_now.year if mon_num <= ref_now.month else ref_now.year - 1
        try:
            dt_obj = timezone.make_aware(datetime.datetime(yr_num, mon_num, day_num, 12, 0))
        except Exception:
            dt_obj = ref_now

        order_id = lines[start + 1].lstrip('#')
        product_name = lines[start + 2] if start + 2 < end else 'Pedido Mercado Livre'
        sale_type = ''
        raw_status = 'EM REVISÃO'
        for k in range(start + 2, end):
            low = lines[k].lower()
            if 'venda direta' in low or 'venda indireta' in low:
                sale_type = lines[k]
            elif low in ('em revisão', 'em revisao', 'aprovada', 'aprovado', 'concluída', 'concluida', 'cancelada', 'pendente'):
                raw_status = lines[k].upper()

        amounts = _extract_brl_sequence(lines, start + 2, end)
        order_value = float(amounts[0]) if len(amounts) >= 1 else 0.0
        commission = float(amounts[1]) if len(amounts) >= 2 else 0.0

        if any(tok in raw_status for tok in ('CANCEL', 'RECUS')):
            continue
        status_label = 'Concluída' if any(tok in raw_status for tok in ('APROV', 'CONCLU')) else 'Pendente'
        origin_channel, origin_group = _match_ml_product_origin(product_name, sale_type, recent_deliveries)

        items.append({
            'conversion_id': f'ml-{order_id}-{idx_b}',
            'date': dt_obj.strftime('%d/%m/%Y'),
            'timestamp': int(dt_obj.timestamp()) - idx_b,
            'store': 'Mercado Livre',
            'product_name': product_name,
            'order_value': order_value,
            'commission': commission,
            'status': status_label,
            'status_raw': raw_status,
            'origin_channel': origin_channel,
            'origin_group': f'{origin_group} ({sale_type})' if sale_type and 'indireta' not in origin_group.lower() else origin_group,
            'utm_content': sale_type,
        })

    return {
        'clicks_month': clicks_month,
        'orders_month': orders_month if orders_month is not None else len(items),
        'total_commission': float(comm_month) if comm_month is not None else round(sum(it['commission'] for it in items), 2),
        'items': items,
        'updated_at': ref_now.strftime('%d/%m/%Y %H:%M'),
        'updated_ts': time.time(),
        'error': '',
    }


def fetch_mercadolivre_sales_report(force_refresh=False, browser=None):
    """
    Lê as vendas reais do mês inteiro direto de mercadolivre.com.br/afiliados/dashboard
    (com cache em disco para carregamento instantâneo).
    """
    import datetime
    from decimal import Decimal
    from urllib.parse import quote
    from .models import MonthlyDeliverySummary

    cached = _load_ml_sales_cache()
    if not force_refresh and cached:
        return cached

    local_now = timezone.localtime(timezone.now())
    month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    next_day = (local_now + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    start_iso = month_start.strftime('%Y-%m-%dT00:00:00.000-03:00')
    end_iso = next_day.strftime('%Y-%m-%dT00:00:00.000-03:00')
    url = f'https://www.mercadolivre.com.br/afiliados/dashboard?filter_time_range={quote(start_iso)}--{quote(end_iso)}#hub'

    owns_browser = browser is None
    temp_tab = None
    orig_tab = None
    try:
        if owns_browser:
            from selenium import webdriver
            from selenium.webdriver.chrome.options import Options
            debugger_address = getattr(settings, 'AFFILIATE_BOT_CHROME_DEBUGGER_ADDRESS', '127.0.0.1:9222')
            opts = Options()
            opts.debugger_address = debugger_address
            browser = webdriver.Chrome(options=opts)
            orig_tab = browser.current_window_handle
            browser.switch_to.new_window('tab')
            temp_tab = browser.current_window_handle

        browser.get(url)
        time.sleep(6)
        text = browser.execute_script('return document.body ? document.body.innerText : ""') or ''
        parsed = _parse_ml_dashboard_sales(text, local_now)

        # Atualiza banco (StoreClickStats e MonthlyDeliverySummary) com totais reais do mês
        if parsed.get('clicks_month') is not None:
            st_obj, _ = StoreClickStats.objects.get_or_create(store=STORE_MERCADOLIVRE)
            st_obj.clicks_month = int(parsed['clicks_month'])
            if parsed.get('orders_month') is not None:
                st_obj.orders_month = int(parsed['orders_month'])
            st_obj.sync_error = ''
            st_obj.last_synced_at = timezone.now()
            st_obj.save()

        if parsed.get('total_commission') is not None and (parsed.get('items') or parsed.get('clicks_month') is not None):
            summary, _ = MonthlyDeliverySummary.objects.get_or_create(
                year=local_now.year,
                month=local_now.month,
            )
            summary.revenue_mercadolivre = Decimal(str(parsed['total_commission'])).quantize(Decimal('0.01'))
            summary.save(update_fields=['revenue_mercadolivre', 'updated_at'])

        _save_ml_sales_cache(parsed)
        return parsed
    except Exception as exc:
        logger.warning('Falha ao ler vendas detalhadas do Mercado Livre: %s', exc)
        if cached:
            return cached
        return {
            'clicks_month': None,
            'orders_month': 0,
            'total_commission': 0.0,
            'items': [],
            'updated_at': '',
            'error': str(exc),
        }
    finally:
        if owns_browser and browser is not None:
            try:
                if temp_tab and temp_tab in browser.window_handles and len(browser.window_handles) > 1:
                    browser.switch_to.window(temp_tab)
                    browser.close()
                if orig_tab and orig_tab in browser.window_handles:
                    browser.switch_to.window(orig_tab)
            except Exception:
                pass


def fetch_unified_sales_report(days=60, force_refresh=False):
    """
    Consolida as vendas reais de TODAS as lojas (Shopee Open API + Mercado Livre Afiliados)
    com lista unificada de produtos vendidos, comissões separadas e resumo por origem.
    """
    from collections import defaultdict
    from decimal import Decimal

    shopee_rep = dict(fetch_shopee_sales_report(days=days, force_refresh=force_refresh))
    ml_rep = dict(fetch_mercadolivre_sales_report(force_refresh=force_refresh))

    all_items = list(shopee_rep.get('items') or []) + list(ml_rep.get('items') or [])
    all_items.sort(key=lambda x: int(x.get('timestamp') or 0), reverse=True)

    origin_agg = defaultdict(lambda: {'origin': '', 'channel': '', 'group': '', 'orders': 0, 'commission': Decimal('0')})
    completed_cnt = 0
    pending_cnt = 0
    total_comm = Decimal('0')

    for it in all_items:
        if it.get('status') == 'Concluída':
            completed_cnt += 1
        else:
            pending_cnt += 1
        comm = Decimal(str(it.get('commission') or 0))
        total_comm += comm
        ch = it.get('origin_channel') or it.get('store') or 'Direto'
        grp = it.get('origin_group') or 'Afiliado'
        origin_key = f'{ch} · {grp}'
        agg = origin_agg[origin_key]
        agg['origin'] = origin_key
        agg['channel'] = ch
        agg['group'] = grp
        agg['orders'] += 1
        agg['commission'] += comm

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

    errors = [e for e in (shopee_rep.get('error'), ml_rep.get('error')) if e]
    local_now = timezone.localtime(timezone.now())

    return {
        'total_orders': len(all_items),
        'completed_orders': completed_cnt,
        'pending_orders': pending_cnt,
        'total_commission': float(total_comm.quantize(Decimal('0.01'))),
        'shopee_orders': int(shopee_rep.get('total_orders') or 0),
        'shopee_commission': float(shopee_rep.get('total_commission') or 0.0),
        'mercadolivre_orders': len(ml_rep.get('items') or []),
        'mercadolivre_commission': float(ml_rep.get('total_commission') or 0.0),
        'by_origin': by_origin,
        'items': all_items,
        'updated_at': local_now.strftime('%d/%m/%Y %H:%M'),
        'error': ' | '.join(errors) if (errors and not all_items) else '',
    }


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
