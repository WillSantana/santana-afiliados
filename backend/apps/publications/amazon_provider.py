"""
Provedor de automação de ofertas e links de afiliado para a Amazon (Brasil).
Mantém o mesmo contrato de saída do provedor do Mercado Livre para reutilizar
fila, filtro de qualidade, balanceamento entre grupos e envio no WhatsApp.
"""

import logging
import re
import time
from urllib.parse import parse_qs, urlsplit

from django.conf import settings

from .product_urls import (
    STORE_AMAZON,
    extract_amazon_asin,
    extract_amazon_item_id,
    is_amazon_url,
    parse_brl_price,
)

logger = logging.getLogger(__name__)


def _first_element(browser, selectors):
    from selenium.common.exceptions import WebDriverException
    from selenium.webdriver.common.by import By

    for selector in selectors:
        try:
            for el in browser.find_elements(By.CSS_SELECTOR, selector):
                if el.is_displayed():
                    return el
        except WebDriverException:
            continue
    return None


def _element_text(browser, selectors):
    from selenium.common.exceptions import WebDriverException
    from selenium.webdriver.common.by import By

    for selector in selectors:
        try:
            for el in browser.find_elements(By.CSS_SELECTOR, selector):
                text = (el.text or el.get_attribute('textContent') or '').strip()
                if text:
                    return text
        except WebDriverException:
            continue
    return ''


def _element_attribute(browser, selectors, attr):
    from selenium.common.exceptions import WebDriverException
    from selenium.webdriver.common.by import By

    for selector in selectors:
        try:
            for el in browser.find_elements(By.CSS_SELECTOR, selector):
                val = (el.get_attribute(attr) or '').strip()
                if val:
                    return val
        except WebDriverException:
            continue
    return ''


def _check_amazon_captcha(browser):
    from .affiliate_watcher import AffiliateAutomationError

    current_url = (browser.current_url or '').lower()
    page_source = (browser.page_source or '')[:4000].lower()
    if (
        'validatecaptcha' in current_url
        or 'captchacharacters' in page_source
        or 'digite os caracteres' in page_source
        or 'enter the characters you see below' in page_source
    ):
        raise AffiliateAutomationError(
            'A Amazon solicitou verificação anti-robô (CAPTCHA). Resolva no Chrome dedicado para continuar.'
        )


def resolve_amazon_product_page(browser, source_link, original_message=''):
    from selenium.common.exceptions import TimeoutException
    from selenium.webdriver.support.ui import WebDriverWait
    from .affiliate_watcher import AffiliateAutomationError

    browser.get(source_link)
    try:
        WebDriverWait(browser, 15).until(
            lambda driver: 'amazon.com.br' in (urlsplit(driver.current_url).hostname or '').lower()
            and (
                _element_text(driver, ('#productTitle',))
                or _element_attribute(driver, ('meta[property="og:title"]',), 'content')
                or 'validatecaptcha' in (driver.current_url or '').lower()
            )
        )
    except TimeoutException:
        pass

    _check_amazon_captcha(browser)

    current_url = browser.current_url or ''
    asin = (
        extract_amazon_asin(current_url)
        or _element_attribute(browser, ('input#ASIN', 'input[name="ASIN"]'), 'value').upper()
        or extract_amazon_asin(_element_attribute(browser, ('link[rel="canonical"]',), 'href'))
    )
    if not asin or not re.fullmatch(r'[A-Z0-9]{10}', asin):
        raise AffiliateAutomationError(
            f'O link da Amazon não resolveu para uma página de produto válida (destino: {current_url[:100]}).'
        )

    product_url = f'https://www.amazon.com.br/dp/{asin}'
    item_id = f'AMZN{asin}'

    title = _element_text(browser, ('#productTitle', 'span#productTitle'))
    if not title:
        title = _element_attribute(browser, ('meta[property="og:title"]',), 'content')
    title = re.sub(r'\s*:\s*Amazon\.com\.br.*$', '', title, flags=re.IGNORECASE).strip()
    if not title or len(title) < 4:
        raise AffiliateAutomationError('Não foi possível confirmar o título do produto na Amazon.')

    price_text = _element_text(
        browser,
        (
            '#corePriceDisplay_desktop_feature_div .priceToPay .a-offscreen',
            '#corePrice_feature_div .a-price .a-offscreen',
            '.a-price.priceToPay .a-offscreen',
            '#priceblock_dealprice',
            '#priceblock_ourprice',
            '#price_inside_buybox',
            '.a-price .a-offscreen',
        ),
    )
    price = parse_brl_price(price_text)
    if price is None:
        whole = _element_text(browser, ('#corePriceDisplay_desktop_feature_div .a-price-whole', '.priceToPay .a-price-whole'))
        frac = _element_text(browser, ('#corePriceDisplay_desktop_feature_div .a-price-fraction', '.priceToPay .a-price-fraction'))
        if whole:
            clean_whole = re.sub(r'[^\d]', '', whole)
            clean_frac = re.sub(r'[^\d]', '', frac) or '00'
            price = parse_brl_price(f'{clean_whole},{clean_frac}')
    if price is None:
        raise AffiliateAutomationError('Não foi possível confirmar o preço atual na página da Amazon.')

    original_text = _element_text(
        browser,
        (
            '#corePriceDisplay_desktop_feature_div .basisPrice .a-offscreen',
            '.basisPrice .a-text-price .a-offscreen',
            '.a-text-price[data-a-strike="true"] .a-offscreen',
            '#listPrice',
        ),
    )
    original_price = parse_brl_price(original_text)
    if original_price is not None and original_price <= price:
        original_price = None

    thumbnail = (
        _element_attribute(browser, ('#landingImage', '#imgBlkFront'), 'data-old-hires')
        or _element_attribute(browser, ('#landingImage', '#imgBlkFront'), 'src')
        or _element_attribute(browser, ('meta[property="og:image"]',), 'content')
    )
    if not thumbnail.startswith('https://'):
        thumbnail = ''

    rating = None
    rating_text = (
        _element_attribute(browser, ('#acrPopover',), 'title')
        or _element_text(browser, ('#acrPopover .a-size-base', '[data-hook="rating-out-of-five"]', '#averageCustomerReviews .a-icon-alt'))
    )
    if rating_text:
        match_rating = re.search(r'(\d(?:[.,]\d)?)', rating_text)
        if match_rating:
            try:
                parsed_rating = float(match_rating.group(1).replace(',', '.'))
                if 0.0 < parsed_rating <= 5.0:
                    rating = parsed_rating
            except ValueError:
                rating = None

    availability_text = _element_text(
        browser,
        ('#availability', '#outOfStock', '#availability_feature_div'),
    ).lower()
    in_stock = not any(
        phrase in availability_text
        for phrase in (
            'não disponível',
            'nao disponivel',
            'atualmente indisponível',
            'atualmente indisponivel',
            'currently unavailable',
            'fora de estoque',
            'esgotado',
        )
    )

    return {
        'item_id': item_id,
        'title': title[:255],
        'price': price,
        'original_price': original_price,
        'product_url': product_url,
        'thumbnail': thumbnail,
        'rating': rating,
        'in_stock': in_stock,
        'store': STORE_AMAZON,
    }


def generate_amazon_affiliate_link(browser, product_url):
    """
    Gera o link de afiliado da Amazon usando a barra SiteStripe (conta logada no Chrome dedicado).
    Se a barra SiteStripe não estiver disponível mas AFFILIATE_BOT_AMAZON_TAG estiver configurada
    no .env, monta o link direto com a tag de associado.
    """
    from selenium.common.exceptions import TimeoutException, WebDriverException
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from .affiliate_watcher import AffiliateAutomationError

    asin = extract_amazon_asin(product_url)
    current_asin = extract_amazon_asin(browser.current_url or '')
    if not current_asin or (asin and current_asin != asin):
        browser.get(product_url)
        time.sleep(1.5)
    _check_amazon_captcha(browser)

    # 1. Tenta via SiteStripe (barra oficial da Amazon Associados no topo da página)
    sitestripe_btn = _first_element(
        browser,
        (
            '#amzn-ss-get-link-button',
            '#amzn-ss-text-link a',
            '#amzn-ss-text-link',
            'button[id*="amzn-ss-get-link"]',
            '[data-amzn-ss-link-type="text"]',
        ),
    )
    if sitestripe_btn is None:
        # Procura por texto no container da SiteStripe
        try:
            for btn in browser.find_elements(By.CSS_SELECTOR, '#amzn-ss-wrap a, #amzn-ss-wrap button'):
                label = (btn.text or btn.get_attribute('title') or '').strip().lower()
                if btn.is_displayed() and any(k in label for k in ('obter link', 'get link', 'texto', 'text')):
                    sitestripe_btn = btn
                    break
        except WebDriverException:
            sitestripe_btn = None

    if sitestripe_btn is not None:
        try:
            sitestripe_btn.click()
        except Exception:
            browser.execute_script('arguments[0].click();', sitestripe_btn)

        def read_sitestripe_link(driver):
            for sel in (
                '#amzn-ss-text-shortlink-textarea',
                '#amzn-ss-text-fulllink-textarea',
                'textarea[id*="amzn-ss"]',
                'input[id*="amzn-ss-text"]',
            ):
                try:
                    for field in driver.find_elements(By.CSS_SELECTOR, sel):
                        val = (field.get_attribute('value') or field.text or '').strip()
                        if val.startswith('https://') and is_amazon_url(val):
                            return val
                except WebDriverException:
                    continue
            return False

        try:
            generated = WebDriverWait(browser, 12, poll_frequency=0.5).until(read_sitestripe_link)
            if generated:
                return generated.strip()
        except TimeoutException:
            logger.warning('SiteStripe foi aberto, mas o link não apareceu dentro de 12s.')

    # 2. Fallback seguro usando a tag de associado configurada no .env (se houver)
    amazon_tag = (getattr(settings, 'AFFILIATE_BOT_AMAZON_TAG', '') or '').strip()
    if amazon_tag and asin:
        return f'https://www.amazon.com.br/dp/{asin}?tag={amazon_tag}'

    raise AffiliateAutomationError(
        'Não foi possível gerar o link de afiliado da Amazon. '
        'Confirme que está logado na sua conta Amazon Associados no Chrome dedicado (barra SiteStripe) '
        'ou configure AFFILIATE_BOT_AMAZON_TAG no .env.'
    )


def validate_amazon_affiliate_link(browser, affiliate_url, expected_item_id):
    from .affiliate_watcher import AffiliateAutomationError

    if not affiliate_url or not is_amazon_url(affiliate_url):
        raise AffiliateAutomationError('O link gerado não é um link válido da Amazon.')

    parsed = urlsplit(affiliate_url)
    hostname = (parsed.hostname or '').lower()
    if hostname in ('amzn.to', 'www.amzn.to', 'a.co', 'www.a.co'):
        browser.get(affiliate_url)
        time.sleep(1.5)
        _check_amazon_captcha(browser)
        resolved_item_id = extract_amazon_item_id(browser.current_url or '')
        if resolved_item_id and resolved_item_id != expected_item_id:
            raise AffiliateAutomationError(
                f'O link afiliado da Amazon redirecionou para outro produto ({resolved_item_id}) diferente do original ({expected_item_id}).'
            )
        return True

    query = parse_qs(parsed.query)
    if not query.get('tag'):
        raise AffiliateAutomationError('O link completo da Amazon não contém o parâmetro tag de afiliado.')
    resolved_item_id = extract_amazon_item_id(affiliate_url)
    if resolved_item_id and resolved_item_id != expected_item_id:
        raise AffiliateAutomationError(
            f'O link afiliado da Amazon aponta para {resolved_item_id}, diferente de {expected_item_id}.'
        )
    return True


AMAZON_AUTO_PAGES = (
    ('Casa e Cozinha', 'https://www.amazon.com.br/gp/bestsellers/kitchen'),
    ('Beleza e Cuidados', 'https://www.amazon.com.br/gp/bestsellers/beauty'),
    ('Esporte e Fitness', 'https://www.amazon.com.br/gp/bestsellers/sports'),
    ('Papelaria e Volta as Aulas', 'https://www.amazon.com.br/gp/bestsellers/office'),
    ('Casa e Utilidades', 'https://www.amazon.com.br/gp/bestsellers/home'),
)


def _extract_amazon_cards_from_html(html_text):
    """Extrai ASIN, título e preço (R$) do HTML server-rendered da Amazon Brasil."""
    import html as html_lib

    cards = []
    seen = set()
    # Localiza cada ocorrência de /dp/<ASIN> e lê o trecho ao redor para título e preço
    for match in re.finditer(r'/dp/([A-Z0-9]{10})', html_text or ''):
        asin = match.group(1).upper()
        if asin in seen:
            continue
        start = max(0, match.start() - 200)
        end = min(len(html_text), match.end() + 2200)
        chunk = html_text[start:end]

        # Título em alt="...", title="..." ou div/span de faceout
        title = ''
        for pat in (
            r'alt="([^"]{12,200})"',
            r'_cDEzb_p13n-sc-css-line-clamp[^"]*"[^>]*>([^<]{12,200})<',
            r'p13n-sc-truncated[^>]*>([^<]{12,200})<',
        ):
            tm = re.search(pat, chunk)
            if tm:
                cand_t = html_lib.unescape(re.sub(r'\s+', ' ', tm.group(1)).strip())
                if len(cand_t) >= 12 and not cand_t.lower().startswith(('r$', 'amazon', 'ir para')):
                    title = cand_t[:180]
                    break
        if not title:
            continue

        # Preço em R$ (ex.: R$ 59,90 ou R$&nbsp;59,90)
        clean_chunk = html_lib.unescape(chunk).replace('\xa0', ' ')
        pm = re.search(r'R\$\s*(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})', clean_chunk)
        price_raw = pm.group(1) if pm else ''
        dm = re.search(r'(\d{1,2})\s*%\s*(?:off|de desconto)', clean_chunk, re.IGNORECASE)
        disc = int(dm.group(1)) if dm else 0

        seen.add(asin)
        cards.append({
            'asin': asin,
            'title': title,
            'price_raw': price_raw,
            'discount_pct': disc,
        })
        if len(cards) >= 35:
            break
    return cards


def _amazon_auto_state_path():
    import os
    base = getattr(settings, 'MEDIA_ROOT', None) or os.path.join(settings.BASE_DIR, 'media')
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, 'amazon_deals_state.json')


def _load_amazon_auto_state():
    import json
    import os
    path = _amazon_auto_state_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return {}


def _save_amazon_auto_state(state):
    import json
    path = _amazon_auto_state_path()
    try:
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(state, fh, ensure_ascii=False, indent=2)
    except Exception:
        pass


def enqueue_amazon_deals_offers(
    browser=None,
    fallback_tab=None,
    max_new=6,
    min_price=25.0,
    max_price=180.0,
    cooldown_hours=6.0,
    force=False,
):
    """
    Buscador leve, seguro e anti-CAPTCHA de ofertas da Amazon Brasil via HTTP direto
    (sem travar ou trocar abas no Chrome dedicado).
    - Roda no máximo a cada `cooldown_hours` (padrão 6h -> ~2x a 3x/dia).
    - Rotaciona 1 página de Mais Vendidos por execução (Casa, Beleza, Fitness, Volta às Aulas).
    - Se a Amazon pedir CAPTCHA, ativa backoff silencioso de 12h sem interromper os demais canais.
    """
    import requests
    from django.utils import timezone
    from .affiliate_watcher import is_recently_published_product
    from .models import IncomingAffiliateOffer, IncomingOfferStatus

    amazon_tag = (getattr(settings, 'AFFILIATE_BOT_AMAZON_TAG', '') or '').strip()
    if not amazon_tag:
        return []

    # Não busca se já houver ofertas suficientes da Amazon aguardando na fila
    pending_amz = IncomingAffiliateOffer.objects.filter(
        store=STORE_AMAZON,
        status=IncomingOfferStatus.PENDING,
    ).count()
    if not force and pending_amz >= max_new:
        return []

    now_ts = time.time()
    state = _load_amazon_auto_state()
    if not force:
        backoff_until = float(state.get('captcha_backoff_until') or 0)
        if now_ts < backoff_until:
            return []
        last_run = float(state.get('last_run_ts') or 0)
        if (now_ts - last_run) < (cooldown_hours * 3600):
            return []

    page_idx = int(state.get('page_index') or 0) % len(AMAZON_AUTO_PAGES)
    cat_label, target_url = AMAZON_AUTO_PAGES[page_idx]
    enqueued = []

    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
            'Accept-Language': 'pt-BR,pt;q=0.9,en-US;q=0.8',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        }
        resp = requests.get(target_url, headers=headers, timeout=15)
        html_text = resp.text or ''
        head_low = html_text[:6000].lower()
        http_blocked = (
            resp.status_code != 200
            or len(html_text) < 25000
            or 'validatecaptcha' in head_low
            or 'captchacharacters' in head_low
            or 'digite os caracteres' in head_low
        )
        raw_cards = [] if http_blocked else _extract_amazon_cards_from_html(html_text)

        # Fallback seguro no Chrome autenticado com timeout rígido de 18s (sem travar 300s)
        if not raw_cards:
            owns_browser = browser is None
            temp_tab = None
            orig_tab = fallback_tab
            prev_timeout = None
            try:
                from selenium.common.exceptions import TimeoutException
                if owns_browser:
                    from selenium import webdriver
                    from selenium.webdriver.chrome.options import Options
                    debugger_address = getattr(settings, 'AFFILIATE_BOT_CHROME_DEBUGGER_ADDRESS', '127.0.0.1:9222')
                    opts = Options()
                    opts.debugger_address = debugger_address
                    browser = webdriver.Chrome(options=opts)

                if orig_tab is None:
                    orig_tab = browser.current_window_handle
                browser.switch_to.new_window('tab')
                temp_tab = browser.current_window_handle
                try:
                    prev_timeout = browser.timeouts.page_load
                except Exception:
                    prev_timeout = 60
                browser.set_page_load_timeout(18)
                try:
                    browser.get(target_url)
                except TimeoutException:
                    try:
                        browser.execute_script('window.stop();')
                    except Exception:
                        pass
                time.sleep(3)
                cur_url = (browser.current_url or '').lower()
                page_html = browser.page_source or ''
                src_head = page_html[:6000].lower()
                if (
                    'validatecaptcha' in cur_url
                    or 'captchacharacters' in src_head
                    or 'digite os caracteres' in src_head
                ):
                    logger.info('Amazon solicitou verificação no garimpo automático; pausa silenciosa de 12h.')
                    state['captcha_backoff_until'] = now_ts + (12 * 3600)
                    state['last_run_ts'] = now_ts
                    _save_amazon_auto_state(state)
                    return []
                raw_cards = _extract_amazon_cards_from_html(page_html)
            finally:
                if browser is not None:
                    try:
                        if prev_timeout:
                            browser.set_page_load_timeout(prev_timeout)
                    except Exception:
                        pass
                    try:
                        if temp_tab and temp_tab in browser.window_handles and len(browser.window_handles) > 1:
                            browser.switch_to.window(temp_tab)
                            browser.close()
                        if orig_tab and orig_tab in browser.window_handles:
                            browser.switch_to.window(orig_tab)
                    except Exception:
                        pass

        if not raw_cards:
            state['last_run_ts'] = now_ts
            state['page_index'] = (page_idx + 1) % len(AMAZON_AUTO_PAGES)
            _save_amazon_auto_state(state)
            return []

        candidates = []
        for item in raw_cards:
            asin = (item.get('asin') or '').strip().upper()
            title = (item.get('title') or '').strip()
            price_val = parse_brl_price(item.get('price_raw') or '')
            disc = int(item.get('discount_pct') or 0)
            if not asin or not title:
                continue
            if price_val is not None and not (min_price <= float(price_val) <= max_price):
                continue
            candidates.append({
                'asin': asin,
                'title': title,
                'price': float(price_val) if price_val is not None else None,
                'discount_pct': disc,
            })

        candidates.sort(key=lambda x: (x['discount_pct'], 1 if x['price'] else 0), reverse=True)

        for cand in candidates:
            if len(enqueued) >= max_new:
                break
            asin = cand['asin']
            title = cand['title']
            item_id = f'AMZN{asin}'
            product_url = f'https://www.amazon.com.br/dp/{asin}'

            if IncomingAffiliateOffer.objects.filter(source_link=product_url).exists():
                continue
            recently_pub, _ = is_recently_published_product(item_id, title=title)
            if recently_pub:
                continue

            disc_txt = f' | {cand["discount_pct"]}% OFF' if cand['discount_pct'] > 0 else ''
            price_txt = f' | R$ {cand["price"]:.2f}'.replace('.', ',') if cand['price'] else ''
            offer = IncomingAffiliateOffer.objects.create(
                source_link=product_url,
                source_group=f'Amazon {cat_label} (Auto)',
                store=STORE_AMAZON,
                original_message=f'[Amazon {cat_label}{disc_txt}{price_txt}] {title}',
                status=IncomingOfferStatus.PENDING,
                received_at=timezone.now(),
            )
            enqueued.append({
                'id': offer.id,
                'asin': asin,
                'title': title,
                'price': cand['price'],
                'discount_pct': cand['discount_pct'],
                'category': cat_label,
            })

        state['last_run_ts'] = now_ts
        state['page_index'] = (page_idx + 1) % len(AMAZON_AUTO_PAGES)
        state['last_category'] = cat_label
        state['last_enqueued'] = len(enqueued)
        _save_amazon_auto_state(state)
        return enqueued
    except Exception as exc:
        logger.warning('Aviso silencioso no garimpo automático da Amazon: %s', exc)
        state['last_run_ts'] = now_ts
        _save_amazon_auto_state(state)
        return []
