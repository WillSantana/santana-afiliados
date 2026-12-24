"""
Consolidação mensal de envios/falhas e análise de ofertas mais expressivas (gritantes).
"""

import math
from collections import defaultdict

from django.db.models import Count, F, Q
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from .models import (
    IncomingAffiliateOffer,
    IncomingOfferStatus,
    MonthlyDeliverySummary,
    PublicationDelivery,
    PublicationDeliveryStatus,
)
from .product_urls import (
    STORE_ALIEXPRESS,
    STORE_AMAZON,
    STORE_MERCADOLIVRE,
    STORE_SHOPEE,
    STORE_TIKTOK,
    get_store_display_name,
)

MONTH_NAMES_PT = {
    1: 'Janeiro',
    2: 'Fevereiro',
    3: 'Março',
    4: 'Abril',
    5: 'Maio',
    6: 'Junho',
    7: 'Julho',
    8: 'Agosto',
    9: 'Setembro',
    10: 'Outubro',
    11: 'Novembro',
    12: 'Dezembro',
}


def format_month_label(year, month):
    name = MONTH_NAMES_PT.get(int(month), f'{int(month):02d}')
    return f'{name}/{year}'


def get_current_month_bounds():
    local_now = timezone.localtime(timezone.now())
    month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return {
        'month_start': month_start,
        'year': local_now.year,
        'month': local_now.month,
        'label': format_month_label(local_now.year, local_now.month),
        'month_name': MONTH_NAMES_PT.get(local_now.month, ''),
    }


def sync_monthly_delivery_summaries():
    """
    Recalcula e persiste em MonthlyDeliverySummary os totais de envios por loja
    (Mercado Livre, Amazon, Shopee, TikTok) e falhas de cada mês.
    """
    buckets = defaultdict(lambda: {
        'sent_total': 0,
        'sent_mercadolivre': 0,
        'sent_amazon': 0,
        'sent_shopee': 0,
        'sent_tiktok': 0,
        'sent_aliexpress': 0,
        'failed_deliveries': 0,
        'failed_offers': 0,
    })

    bounds = get_current_month_bounds()
    current_key = (bounds['year'], bounds['month'])
    # Garante que o mês vigente sempre exista na tabela (mesmo zerado no dia 1)
    _ = buckets[current_key]

    delivery_rows = (
        PublicationDelivery.objects
        .annotate(
            month_dt=TruncMonth('sent_at'),
            effective_store=Coalesce('incoming_offer__store', 'publication__product__store'),
        )
        .values('month_dt', 'status', 'effective_store')
        .annotate(total=Count('id'))
    )

    for row in delivery_rows:
        month_dt = row['month_dt']
        if not month_dt:
            continue
        key = (month_dt.year, month_dt.month)
        count = int(row['total'] or 0)
        status_val = row['status']
        store_val = (row['effective_store'] or STORE_MERCADOLIVRE).lower()

        if status_val == PublicationDeliveryStatus.SUCCESS:
            buckets[key]['sent_total'] += count
            if store_val == STORE_MERCADOLIVRE:
                buckets[key]['sent_mercadolivre'] += count
            elif store_val == STORE_AMAZON:
                buckets[key]['sent_amazon'] += count
            elif store_val == STORE_SHOPEE:
                buckets[key]['sent_shopee'] += count
            elif store_val == STORE_TIKTOK:
                buckets[key]['sent_tiktok'] += count
            elif store_val == STORE_ALIEXPRESS:
                buckets[key]['sent_aliexpress'] += count
        elif status_val == PublicationDeliveryStatus.FAILED:
            buckets[key]['failed_deliveries'] += count

    failed_offer_rows = (
        IncomingAffiliateOffer.objects
        .filter(status=IncomingOfferStatus.FAILED)
        .exclude(
            Q(error_message__icontains='social')
            | Q(error_message__icontains='/social/')
            | Q(source_link__icontains='/social/')
        )
        .annotate(month_dt=TruncMonth('received_at'))
        .values('month_dt')
        .annotate(total=Count('id'))
    )

    for row in failed_offer_rows:
        month_dt = row['month_dt']
        if not month_dt:
            continue
        key = (month_dt.year, month_dt.month)
        buckets[key]['failed_offers'] += int(row['total'] or 0)

    for (year, month), data in buckets.items():
        MonthlyDeliverySummary.objects.update_or_create(
            year=year,
            month=month,
            defaults=data,
        )

    rows = MonthlyDeliverySummary.objects.all().order_by('-year', '-month')
    result = []
    for item in rows:
        result.append({
            'year': item.year,
            'month': item.month,
            'month_label': format_month_label(item.year, item.month),
            'is_current': (item.year, item.month) == current_key,
            'sent_total': item.sent_total,
            'sent_mercadolivre': item.sent_mercadolivre,
            'sent_amazon': item.sent_amazon,
            'sent_shopee': item.sent_shopee,
            'sent_tiktok': item.sent_tiktok,
            'sent_aliexpress': item.sent_aliexpress,
            'failed_deliveries': item.failed_deliveries,
            'failed_offers': item.failed_offers,
            'revenue_mercadolivre': float(item.revenue_mercadolivre or 0),
            'revenue_amazon': float(item.revenue_amazon or 0),
            'revenue_shopee': float(item.revenue_shopee or 0),
            'revenue_tiktok': float(item.revenue_tiktok or 0),
            'revenue_aliexpress': float(item.revenue_aliexpress or 0),
            'revenue_other': float(item.revenue_other or 0),
            'revenue_total': float(item.revenue_total or 0),
            'updated_at': item.updated_at.isoformat() if item.updated_at else None,
        })
    return result


def compute_site_offer_analysis():
    """
    Analisa todas as ofertas publicadas que já passaram pelo site para criar
    parâmetros de comparação (média de desconto, economia média e maior desconto).
    """
    qs = (
        IncomingAffiliateOffer.objects
        .filter(
            status=IncomingOfferStatus.PUBLISHED,
            product__isnull=False,
        )
        .values_list('product__price', 'product__original_price')
    )

    total_analyzed = 0
    discounts = []
    savings_list = []

    for price, orig in qs:
        total_analyzed += 1
        if price is None or orig is None:
            continue
        price_f = float(price)
        orig_f = float(orig)
        if orig_f > price_f > 0:
            pct = ((orig_f - price_f) / orig_f) * 100.0
            if 1.0 <= pct <= 95.0:
                discounts.append(pct)
                savings_list.append(orig_f - price_f)

    avg_discount = round(sum(discounts) / len(discounts), 1) if discounts else 0.0
    max_discount = round(max(discounts)) if discounts else 0
    avg_savings = round(sum(savings_list) / len(savings_list), 2) if savings_list else 0.0

    return {
        'total_offers_analyzed': total_analyzed,
        'offers_with_discount': len(discounts),
        'avg_discount_pct': avg_discount,
        'max_discount_pct': max_discount,
        'avg_savings_brl': avg_savings,
    }


def _score_offer(price_val, orig_val, discount_pct, coupon, deliveries_count):
    savings_brl = max(0.0, (orig_val - price_val)) if (orig_val and price_val and orig_val > price_val) else 0.0
    # Peso principal no desconto %, somado a bônus logarítmico pela economia em R$
    discount_score = discount_pct * 1.35
    savings_score = min(38.0, math.log1p(savings_brl) * 5.8) if savings_brl > 0 else 0.0
    coupon_bonus = 6.0 if (coupon or '').strip() else 0.0
    reach_bonus = min(10.0, (deliveries_count or 0) * 1.2)
    return round(discount_score + savings_score + coupon_bonus + reach_bonus, 1), round(savings_brl, 2)


def _build_highlight_meta(discount_pct, savings_brl, site_analysis, rank_idx):
    avg_disc = float((site_analysis or {}).get('avg_discount_pct') or 0.0)
    ratio = round(discount_pct / avg_disc, 1) if (avg_disc >= 5 and discount_pct > 0) else 0.0

    if rank_idx == 0:
        badge = 'OFERTA MAIS GRITANTE'
    elif savings_brl >= 150:
        badge = 'MEGA ECONOMIA'
    elif discount_pct >= 45:
        badge = 'DESCONTO AGRESSIVO'
    else:
        badge = 'DESTAQUE DO GARIMPO'

    parts = []
    if discount_pct > 0 and ratio >= 1.3:
        parts.append(f'{discount_pct}% OFF ({ratio}x acima da média do site)')
    elif discount_pct > 0:
        parts.append(f'{discount_pct}% OFF')

    if savings_brl >= 20:
        savings_fmt = f'R$ {savings_brl:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
        parts.append(f'economia de {savings_fmt}')

    reason = ' · '.join(parts) if parts else 'Alta relevância nas publicações'
    return badge, reason


def select_standout_offers(offers_qs, site_analysis=None, limit=4):
    """
    Seleciona as ofertas mais gritantes/expressivas de um queryset de IncomingAffiliateOffer,
    ranqueadas pela combinação de desconto %, economia em R$, cupom e alcance.
    """
    if site_analysis is None:
        site_analysis = compute_site_offer_analysis()

    annotated = (
        offers_qs
        .filter(status=IncomingOfferStatus.PUBLISHED, product__isnull=False)
        .select_related('product')
        .annotate(
            deliveries_count=Count(
                'deliveries',
                filter=Q(deliveries__status=PublicationDeliveryStatus.SUCCESS),
            )
        )
        .order_by('-published_at', '-id')[:250]
    )

    candidates = []
    seen_item_ids = set()

    for offer in annotated:
        prod = offer.product
        if not prod:
            continue
        item_key = prod.item_id or f'offer-{offer.id}'
        if item_key in seen_item_ids:
            continue

        price_val = float(prod.price) if prod.price is not None else 0.0
        orig_val = float(prod.original_price) if prod.original_price is not None else None
        discount_pct = 0
        if orig_val and orig_val > price_val > 0:
            discount_pct = round(((orig_val - price_val) / orig_val) * 100)

        # Ignora distorções irreais (>95%)
        if discount_pct > 95:
            discount_pct = 0
            orig_val = None

        deal_score, savings_brl = _score_offer(
            price_val=price_val,
            orig_val=orig_val,
            discount_pct=discount_pct,
            coupon=offer.coupon,
            deliveries_count=getattr(offer, 'deliveries_count', 0),
        )
        seen_item_ids.add(item_key)
        store_key = offer.store or prod.store or STORE_MERCADOLIVRE
        candidates.append({
            'id': str(offer.id),
            'item_id': prod.item_id,
            'title': prod.title,
            'thumbnail': prod.thumbnail or '',
            'store': store_key,
            'store_label': get_store_display_name(store_key),
            'category': prod.category or 'other',
            'price': round(price_val, 2),
            'original_price': round(orig_val, 2) if orig_val else None,
            'discount_pct': discount_pct,
            'savings_brl': savings_brl,
            'coupon': (offer.coupon or '').strip(),
            'deliveries_count': getattr(offer, 'deliveries_count', 0),
            'deal_score': deal_score,
            'affiliate_url': offer.affiliate_url or prod.affiliate_url or prod.product_url,
            'published_at': offer.published_at.isoformat() if offer.published_at else None,
        })

    # Prioriza ofertas com desconto/economia reais, depois pelo score
    candidates.sort(
        key=lambda item: (
            1 if item['discount_pct'] > 0 else 0,
            item['deal_score'],
            item['savings_brl'],
            item['deliveries_count'],
        ),
        reverse=True,
    )

    selected = candidates[:limit]
    for idx, item in enumerate(selected):
        badge, reason = _build_highlight_meta(
            discount_pct=item['discount_pct'],
            savings_brl=item['savings_brl'],
            site_analysis=site_analysis,
            rank_idx=idx,
        )
        item['highlight_badge'] = badge
        item['highlight_reason'] = reason

    return selected
