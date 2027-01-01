"""
Leitura automática do quadro de respostas (enquetes e pedidos) do Grupo VIP
e pontuação de prioridade na fila de ofertas para postar exatamente o que o grupo deseja.
"""

import json
import logging
import re
import time
import unicodedata
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

_PREFS_CACHE = {'ts': 0.0, 'data': None}

TOPIC_OPTIONS = [
    {
        'key': 'home',
        'label': '🏠 Casa e Cozinha',
        'poll_match': ('casa e cozinha', 'casa', 'cozinha'),
        'categories': ('home',),
        'keywords_re': re.compile(
            r'(cozinha|panela|air ?fryer|cafeteira|liquidificador|aspirador|cama|mesa|banho|'
            r'organizador|casa|eletro|mop|ventilador|ferro|garrafa t[eé]rmica|espelho|frigideira|jogo de)',
            re.IGNORECASE,
        ),
    },
    {
        'key': 'market',
        'label': '🛒 Mercado e Limpeza',
        'poll_match': ('mercado e limpeza', 'mercado', 'limpeza'),
        'categories': (),
        'keywords_re': re.compile(
            r'(sab[aã]o|amaciante|detergente|caf[eé]|azeite|papel higi[eê]nico|desinfetante|'
            r'mercado|suplemento|whey|creatina|shampoo|sabonete|len[cç]o|limpeza|omo|ariel|downy|nescaf[eé]|c[aá]psula)',
            re.IGNORECASE,
        ),
    },
    {
        'key': 'beauty_fashion',
        'label': '✨ Beleza e Moda',
        'poll_match': ('beleza e moda', 'beleza', 'moda'),
        'categories': ('beauty', 'fashion'),
        'keywords_re': re.compile(
            r'(perfume|skincare|maquiagem|batom|protetor solar|creme|cabelo|camiseta|cal[cç]a|'
            r't[eê]nis|vestido|bolsa|rel[oó]gio|moda|roupa|body splash|natura|botic[aá]rio|eudora|hidratante|regata)',
            re.IGNORECASE,
        ),
    },
    {
        'key': 'technology',
        'label': '📱 Celular e Tecnologia',
        'poll_match': ('celular e tecnologia', 'tecnologia', 'celular'),
        'categories': ('technology',),
        'keywords_re': re.compile(
            r'(celular|smartphone|fone|headset|teclado|mouse|ssd|notebook|monitor|tablet|'
            r'carregador|power ?bank|smartwatch|caixa de som|jbl|samsung|xiaomi|motorola|gamer|tv|alexa|fire ?tv)',
            re.IGNORECASE,
        ),
    },
    {
        'key': 'baby_pet',
        'label': '👶 Bebê, Pets e Dia a Dia',
        'poll_match': ('bebe, pets e dia a dia', 'bebe, pets', 'pets e dia a dia', 'bebe'),
        'categories': (),
        'keywords_re': re.compile(
            r'(beb[eê]|fralda|infantil|crian[cç]a|brinquedo|pet|cachorr|c[aã]o|c[aã]es|gato|'
            r'tapete higi[eê]nico|ra[cç][aã]o|coleira|arranhador|mamadeira|carrinho de beb[eê]|petisco)',
            re.IGNORECASE,
        ),
    },
]

PRICE_BAND_OPTIONS = [
    {
        'key': 'up_to_50',
        'label': '💸 Até R$ 50',
        'poll_match': ('ate r$ 50', 'ate r$50', 'ate 50'),
        'min_price': 0.0,
        'max_price': 55.0,
    },
    {
        'key': '50_to_150',
        'label': '🛍️ R$ 50 a R$ 150',
        'poll_match': ('r$ 50 a r$ 150', '50 a 150'),
        'min_price': 45.0,
        'max_price': 160.0,
    },
    {
        'key': '150_to_350',
        'label': '⚡ R$ 150 a R$ 350',
        'poll_match': ('r$ 150 a r$ 350', '150 a 350'),
        'min_price': 140.0,
        'max_price': 360.0,
    },
    {
        'key': 'any_big_discount',
        'label': '🔥 Qualquer valor (descontão)',
        'poll_match': ('qualquer valor', 'descontao'),
        'min_price': None,
        'max_price': None,
    },
]


def _norm(text):
    if not text:
        return ''
    decomposed = unicodedata.normalize('NFKD', str(text))
    cleaned = ''.join(ch for ch in decomposed if not unicodedata.combining(ch) and ord(ch) <= 0xFFFF)
    return re.sub(r'\s+', ' ', cleaned).strip().lower()


def get_vip_preferences_path():
    return Path(settings.BASE_DIR) / '.vip_poll_preferences.json'


def load_vip_poll_preferences(use_cache=True):
    now_mono = time.monotonic()
    if use_cache and _PREFS_CACHE['data'] is not None and (now_mono - _PREFS_CACHE['ts']) < 120:
        return _PREFS_CACHE['data']

    path = get_vip_preferences_path()
    default_data = {
        'updated_at': None,
        'topic_votes': {},
        'top_topics': [],
        'price_votes': {},
        'preferred_price_band': None,
        'preferred_price_label': '',
        'summary': 'Aguardando votos nas enquetes do Grupo VIP.',
    }
    if not path.exists():
        _PREFS_CACHE['ts'] = now_mono
        _PREFS_CACHE['data'] = default_data
        return default_data

    try:
        data = json.loads(path.read_text(encoding='utf-8')) or default_data
    except Exception:
        data = default_data
    _PREFS_CACHE['ts'] = now_mono
    _PREFS_CACHE['data'] = data
    return data


def _extract_vote_count_from_line(line):
    """Extrai contagem inteira de votos de uma linha do WhatsApp Web (ex.: '4' ou '4 votos')."""
    txt = (line or '').strip()
    if re.fullmatch(r'\d{1,4}', txt):
        return int(txt)
    m = re.fullmatch(r'(\d{1,4})\s*votos?', txt, flags=re.IGNORECASE)
    if m:
        return int(m.group(1))
    return None


def sync_vip_poll_preferences_from_text(raw_chat_text):
    """
    Analisa o texto visível do chat do Grupo VIP (#main), extrai os votos das enquetes
    semanais (categorias e faixa de preço) e salva em `.vip_poll_preferences.json`.
    """
    if not raw_chat_text:
        return None

    lines = [ln.strip() for ln in str(raw_chat_text).splitlines() if ln.strip()]
    if not lines:
        return None

    topic_votes = {}
    price_votes = {}

    for idx, line in enumerate(lines):
        norm_line = _norm(line)
        if not norm_line or len(norm_line) > 80:
            continue

        # Procura contagem de votos na própria linha final ou nas 2 linhas imediatamente seguintes
        votes = None
        tail_m = re.search(r'(\d{1,4})\s*$', norm_line)
        for offset in (1, 2):
            if idx + offset < len(lines):
                cand = _extract_vote_count_from_line(lines[idx + offset])
                if cand is not None:
                    votes = cand
                    break
        if votes is None and tail_m and not any(tok in norm_line for tok in ('r$ 50', 'r$ 150', 'r$ 350')):
            votes = int(tail_m.group(1))

        if votes is None:
            continue

        for opt in TOPIC_OPTIONS:
            if any(p in norm_line for p in opt['poll_match']):
                topic_votes[opt['key']] = max(topic_votes.get(opt['key'], 0), votes)
                break

        for opt in PRICE_BAND_OPTIONS:
            if any(p in norm_line for p in opt['poll_match']):
                price_votes[opt['key']] = max(price_votes.get(opt['key'], 0), votes)
                break

    if not topic_votes and not price_votes:
        return None

    existing = load_vip_poll_preferences(use_cache=False)
    merged_topics = dict(existing.get('topic_votes') or {})
    merged_topics.update(topic_votes)
    merged_prices = dict(existing.get('price_votes') or {})
    merged_prices.update(price_votes)

    topic_label_map = {o['key']: o['label'] for o in TOPIC_OPTIONS}
    price_label_map = {o['key']: o['label'] for o in PRICE_BAND_OPTIONS}

    top_topics = [
        {'key': k, 'label': topic_label_map.get(k, k), 'votes': v}
        for k, v in sorted(merged_topics.items(), key=lambda kv: kv[1], reverse=True)
        if v > 0
    ]

    ranked_prices = sorted(
        [(k, v) for k, v in merged_prices.items() if v > 0],
        key=lambda kv: kv[1],
        reverse=True,
    )
    preferred_price_band = ranked_prices[0][0] if ranked_prices else existing.get('preferred_price_band')
    preferred_price_label = price_label_map.get(preferred_price_band, '') if preferred_price_band else ''

    summary_parts = []
    if top_topics:
        top_str = ', '.join(f"{t['label']} ({t['votes']})" for t in top_topics[:2])
        summary_parts.append(f'Mais votados: {top_str}')
    if preferred_price_label:
        summary_parts.append(f'Faixa preferida: {preferred_price_label}')

    payload = {
        'updated_at': timezone.now().isoformat(),
        'topic_votes': merged_topics,
        'top_topics': top_topics,
        'price_votes': merged_prices,
        'preferred_price_band': preferred_price_band,
        'preferred_price_label': preferred_price_label,
        'summary': ' · '.join(summary_parts) if summary_parts else 'Enquete detectada no Grupo VIP (aguardando primeiros votos).',
    }

    try:
        get_vip_preferences_path().write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding='utf-8',
        )
        _PREFS_CACHE['ts'] = time.monotonic()
        _PREFS_CACHE['data'] = payload
        logger.info('Preferências do Grupo VIP atualizadas pelas enquetes: %s', payload['summary'])
    except Exception:
        logger.warning('Falha ao salvar preferências das enquetes do Grupo VIP.', exc_info=True)

    return payload


def score_offer_against_vip_preferences(offer):
    """
    Calcula bônus de prioridade na fila para ofertas alinhadas aos votos das enquetes do Grupo VIP.
    - Categoria #1 mais votada: +45 pts | #2: +25 pts | outras votadas: +12 pts
    - Faixa de preço mais votada: +25 pts
    """
    prefs = load_vip_poll_preferences(use_cache=True)
    top_topics = prefs.get('top_topics') or []
    pref_price = prefs.get('preferred_price_band')
    if not top_topics and not pref_price:
        return 0

    prod = offer.product if getattr(offer, 'product_id', None) else None
    title_text = ' '.join(
        part for part in (
            getattr(prod, 'title', '') if prod else '',
            getattr(offer, 'original_message', '') or '',
        ) if part
    )
    prod_cat = (getattr(prod, 'category', '') or '').strip().lower() if prod else ''
    price_val = float(getattr(prod, 'price', 0) or 0) if prod else 0.0
    disc_val = int(getattr(prod, 'discount_percentage', 0) or 0) if prod else 0

    bonus = 0
    topic_meta_map = {o['key']: o for o in TOPIC_OPTIONS}
    for rank_idx, topic_entry in enumerate(top_topics):
        opt = topic_meta_map.get(topic_entry.get('key'))
        if not opt:
            continue
        matched = (prod_cat and prod_cat in opt['categories']) or bool(opt['keywords_re'].search(title_text))
        if matched:
            if rank_idx == 0:
                bonus += 45
            elif rank_idx == 1:
                bonus += 25
            else:
                bonus += 12
            break

    if pref_price:
        band_meta = next((b for b in PRICE_BAND_OPTIONS if b['key'] == pref_price), None)
        if band_meta:
            if pref_price == 'any_big_discount':
                if disc_val >= 40:
                    bonus += 25
            elif price_val > 0 and band_meta['min_price'] is not None and band_meta['max_price'] is not None:
                if band_meta['min_price'] <= price_val <= band_meta['max_price']:
                    bonus += 25

    return bonus
