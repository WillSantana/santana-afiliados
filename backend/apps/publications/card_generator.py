"""
Gerador automático de Card Visual de Ofertas (1080x1080 PNG) para WhatsApp/Telegram.
Combina foto limpa do produto + selo de desconto + preço riscado + preço atual + economia em reais.
"""

import hashlib
import io
import logging
import os
import tempfile
import textwrap
from pathlib import Path
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


def _format_brl(value):
    num = float(value)
    return f'R$ {num:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def _load_font(size, bold=False):
    from PIL import ImageFont

    candidates = (
        ['segoeuib.ttf', 'arialbd.ttf', 'DejaVuSans-Bold.ttf']
        if bold
        else ['segoeui.ttf', 'arial.ttf', 'DejaVuSans.ttf']
    )
    win_fonts = Path(os.environ.get('WINDIR', 'C:\\Windows')) / 'Fonts'
    for name in candidates:
        for base in (win_fonts, Path('/usr/share/fonts/truetype/dejavu')):
            candidate_path = base / name
            if candidate_path.exists():
                try:
                    return ImageFont.truetype(str(candidate_path), size=size)
                except Exception:
                    continue
        try:
            return ImageFont.truetype(name, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def _download_image_bytes(url, timeout=10):
    if not url or not str(url).startswith(('http://', 'https://')):
        return None
    req = Request(
        str(url),
        headers={
            'User-Agent': (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36'
            )
        },
    )
    with urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    return data if data and len(data) > 512 else None


def generate_offer_card_image(
    title,
    price,
    original_price=None,
    discount_pct=0,
    store_label='',
    thumbnail_url='',
    coupon='',
    brand_name='GARIMPO DE OFERTAS',
):
    """
    Gera um card visual 1080x1080 PNG em pasta temporária e retorna o caminho absoluto.
    Retorna None caso a imagem do produto não possa ser baixada ou processada.
    """
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        logger.warning('Pillow não instalado; pulando geração de card visual.')
        return None

    try:
        raw_bytes = _download_image_bytes(thumbnail_url)
        if not raw_bytes:
            return None
        prod_img = Image.open(io.BytesIO(raw_bytes)).convert('RGBA')
    except Exception:
        logger.warning('Não foi possível baixar thumbnail para o card visual: %s', thumbnail_url)
        return None

    try:
        W, H = 1080, 1080
        TOP_H = 690
        canvas = Image.new('RGB', (W, H), (255, 255, 255))
        draw = ImageDraw.Draw(canvas)

        # Área superior branca com foto do produto centralizada
        max_w, max_h = 840, 520
        prod_img.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
        bg_paste = Image.new('RGB', prod_img.size, (255, 255, 255))
        bg_paste.paste(prod_img, mask=prod_img.split()[3] if prod_img.mode == 'RGBA' else None)
        px = (W - prod_img.width) // 2
        py = 115 + (max_h - prod_img.height) // 2
        canvas.paste(bg_paste, (px, py))

        # Selo de desconto (topo esquerdo)
        price_val = float(price)
        orig_val = float(original_price) if original_price else None
        calc_discount = int(discount_pct or 0)
        if not calc_discount and orig_val and orig_val > price_val > 0:
            calc_discount = round(((orig_val - price_val) / orig_val) * 100)

        font_badge = _load_font(34, bold=True)
        font_store = _load_font(28, bold=True)
        font_title = _load_font(38, bold=True)
        font_old = _load_font(32, bold=False)
        font_now = _load_font(74, bold=True)
        font_save = _load_font(28, bold=True)
        font_brand = _load_font(24, bold=True)

        if calc_discount > 0:
            badge_text = f'-{calc_discount}% OFF'
            bbox = draw.textbbox((0, 0), badge_text, font=font_badge)
            bw = (bbox[2] - bbox[0]) + 46
            bh = (bbox[3] - bbox[1]) + 26
            draw.rounded_rectangle([38, 36, 38 + bw, 36 + bh], radius=14, fill=(220, 38, 38))
            draw.text((38 + 23, 36 + 11), badge_text, font=font_badge, fill=(255, 255, 255))

        if store_label:
            st_text = str(store_label).strip()
            bbox = draw.textbbox((0, 0), st_text, font=font_store)
            sw = (bbox[2] - bbox[0]) + 42
            sh = (bbox[3] - bbox[1]) + 24
            sx = W - 38 - sw
            draw.rounded_rectangle([sx, 38, sx + sw, 38 + sh], radius=12, fill=(15, 23, 42))
            draw.text((sx + 21, 38 + 10), st_text, font=font_store, fill=(255, 255, 255))

        # Faixa inferior escura limpa (alto contraste e legibilidade no celular)
        draw.rectangle([0, TOP_H, W, H], fill=(15, 23, 42))
        draw.rectangle([0, TOP_H, W, TOP_H + 6], fill=(16, 185, 129))

        # Título limpo em até 2 linhas
        clean_title = ' '.join(str(title or '').split())
        wrapped = textwrap.wrap(clean_title, width=42)[:2]
        if len(wrapped) == 2 and len(clean_title) > 84:
            wrapped[1] = wrapped[1].rstrip(' .,;:-') + '...'

        ty = TOP_H + 34
        for line in wrapped:
            draw.text((48, ty), line, font=font_title, fill=(248, 250, 252))
            ty += 48

        # Preço antigo riscado + preço atual em verde esmeralda
        price_y = TOP_H + 150
        if orig_val and orig_val > price_val:
            old_text = f'De {_format_brl(orig_val)}'
            draw.text((48, price_y), old_text, font=font_old, fill=(148, 163, 184))
            ob = draw.textbbox((48, price_y), old_text, font=font_old)
            mid_y = (ob[1] + ob[3]) // 2 + 2
            draw.line([(ob[0], mid_y), (ob[2], mid_y)], fill=(148, 163, 184), width=3)
            price_y += 42

        now_text = _format_brl(price_val)
        draw.text((48, price_y), now_text, font=font_now, fill=(52, 211, 153))

        # Pill de economia em reais (e/ou cupom) à direita
        savings = (orig_val - price_val) if (orig_val and orig_val > price_val) else 0
        pill_x = 48
        pill_y = H - 72
        if savings >= 5:
            save_text = f'Economize {_format_brl(savings)}'
            sb = draw.textbbox((0, 0), save_text, font=font_save)
            sw = (sb[2] - sb[0]) + 34
            sh = (sb[3] - sb[1]) + 18
            draw.rounded_rectangle([pill_x, pill_y, pill_x + sw, pill_y + sh], radius=10, fill=(6, 95, 70))
            draw.text((pill_x + 17, pill_y + 7), save_text, font=font_save, fill=(209, 250, 229))
            pill_x += sw + 16

        if coupon:
            cp_text = f'CUPOM: {str(coupon).strip()[:18]}'
            cb = draw.textbbox((0, 0), cp_text, font=font_save)
            cw = (cb[2] - cb[0]) + 34
            ch = (cb[3] - cb[1]) + 18
            draw.rounded_rectangle([pill_x, pill_y, pill_x + cw, pill_y + ch], radius=10, fill=(234, 88, 12))
            draw.text((pill_x + 17, pill_y + 7), cp_text, font=font_save, fill=(255, 255, 255))

        # Assinatura discreta da marca no canto inferior direito
        brand_str = str(brand_name or 'GARIMPO DE OFERTAS').upper()
        bb = draw.textbbox((0, 0), brand_str, font=font_brand)
        bw = bb[2] - bb[0]
        draw.text((W - 48 - bw, H - 62), brand_str, font=font_brand, fill=(148, 163, 184))

        digest = hashlib.md5(f'{clean_title}|{price_val}|{thumbnail_url}'.encode('utf-8')).hexdigest()[:12]
        out_path = Path(tempfile.gettempdir()) / f'garimpo_card_{digest}.png'
        canvas.save(str(out_path), format='PNG', optimize=True)
        return str(out_path)
    except Exception:
        logger.warning('Falha ao renderizar card visual da oferta.', exc_info=True)
        return None


def generate_vertical_pin_image(
    title,
    price,
    original_price=None,
    discount_pct=0,
    store_label='',
    thumbnail_url='',
    coupon='',
    brand_name='GARIMPO DE OFERTAS',
    format_type='pinterest',
    output_dir=None,
    filename_prefix='pin',
):
    """
    Gera card vertical otimizado para Pinterest (1000x1500) ou Stories/Reels (1080x1920).
    Retorna o caminho absoluto do PNG gerado, ou None em caso de erro.
    """
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        logger.warning('Pillow não instalado; pulando geração de Pin vertical.')
        return None

    try:
        raw_bytes = _download_image_bytes(thumbnail_url)
        if not raw_bytes:
            return None
        prod_img = Image.open(io.BytesIO(raw_bytes)).convert('RGBA')
    except Exception:
        logger.warning('Não foi possível baixar thumbnail para o Pin vertical: %s', thumbnail_url)
        return None

    try:
        if format_type == 'story':
            W, H, TOP_H = 1080, 1920, 1080
        else:
            W, H, TOP_H = 1000, 1500, 860

        canvas = Image.new('RGB', (W, H), (255, 255, 255))
        draw = ImageDraw.Draw(canvas)

        # Foto centralizada com respiro na área superior
        max_w = int(W * 0.80)
        max_h = int(TOP_H * 0.72)
        prod_img.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
        bg_paste = Image.new('RGB', prod_img.size, (255, 255, 255))
        bg_paste.paste(prod_img, mask=prod_img.split()[3] if prod_img.mode == 'RGBA' else None)
        px = (W - prod_img.width) // 2
        py = 130 + (max_h - prod_img.height) // 2
        canvas.paste(bg_paste, (px, py))

        price_val = float(price)
        orig_val = float(original_price) if original_price else None
        calc_discount = int(discount_pct or 0)
        if not calc_discount and orig_val and orig_val > price_val > 0:
            calc_discount = round(((orig_val - price_val) / orig_val) * 100)

        font_badge = _load_font(36, bold=True)
        font_store = _load_font(28, bold=True)
        font_title = _load_font(42, bold=True)
        font_old = _load_font(34, bold=False)
        font_now = _load_font(84, bold=True)
        font_save = _load_font(30, bold=True)
        font_cta = _load_font(30, bold=True)

        if calc_discount > 0:
            badge_text = f'-{calc_discount}% OFF'
            bbox = draw.textbbox((0, 0), badge_text, font=font_badge)
            bw = (bbox[2] - bbox[0]) + 48
            bh = (bbox[3] - bbox[1]) + 28
            draw.rounded_rectangle([40, 40, 40 + bw, 40 + bh], radius=16, fill=(220, 38, 38))
            draw.text((40 + 24, 40 + 11), badge_text, font=font_badge, fill=(255, 255, 255))

        if store_label:
            st_text = str(store_label).strip()
            bbox = draw.textbbox((0, 0), st_text, font=font_store)
            sw = (bbox[2] - bbox[0]) + 42
            sh = (bbox[3] - bbox[1]) + 24
            sx = W - 40 - sw
            draw.rounded_rectangle([sx, 42, sx + sw, 42 + sh], radius=14, fill=(15, 23, 42))
            draw.text((sx + 21, 42 + 10), st_text, font=font_store, fill=(255, 255, 255))

        # Bloco inferior de alta conversão
        draw.rectangle([0, TOP_H, W, H], fill=(15, 23, 42))
        draw.rectangle([0, TOP_H, W, TOP_H + 8], fill=(16, 185, 129))

        clean_title = ' '.join(str(title or '').split())
        wrapped = textwrap.wrap(clean_title, width=34)[:3]
        if len(wrapped) == 3 and len(clean_title) > 102:
            wrapped[2] = wrapped[2].rstrip(' .,;:-') + '...'

        ty = TOP_H + 44
        for line in wrapped:
            draw.text((52, ty), line, font=font_title, fill=(248, 250, 252))
            ty += 54

        price_y = ty + 24
        if orig_val and orig_val > price_val:
            old_text = f'De {_format_brl(orig_val)}'
            draw.text((52, price_y), old_text, font=font_old, fill=(148, 163, 184))
            ob = draw.textbbox((52, price_y), old_text, font=font_old)
            mid_y = (ob[1] + ob[3]) // 2 + 2
            draw.line([(ob[0], mid_y), (ob[2], mid_y)], fill=(148, 163, 184), width=3)
            price_y += 46

        draw.text((52, price_y), _format_brl(price_val), font=font_now, fill=(52, 211, 153))

        savings = (orig_val - price_val) if (orig_val and orig_val > price_val) else 0
        pill_x = 52
        pill_y = price_y + 112
        if savings >= 5:
            save_text = f'Economize {_format_brl(savings)}'
            sb = draw.textbbox((0, 0), save_text, font=font_save)
            sw = (sb[2] - sb[0]) + 36
            sh = (sb[3] - sb[1]) + 20
            draw.rounded_rectangle([pill_x, pill_y, pill_x + sw, pill_y + sh], radius=12, fill=(6, 95, 70))
            draw.text((pill_x + 18, pill_y + 8), save_text, font=font_save, fill=(209, 250, 229))
            pill_x += sw + 18

        if coupon:
            cp_text = f'CUPOM: {str(coupon).strip()[:16]}'
            cb = draw.textbbox((0, 0), cp_text, font=font_save)
            cw = (cb[2] - cb[0]) + 36
            ch = (cb[3] - cb[1]) + 20
            draw.rounded_rectangle([pill_x, pill_y, pill_x + cw, pill_y + ch], radius=12, fill=(234, 88, 12))
            draw.text((pill_x + 18, pill_y + 8), cp_text, font=font_save, fill=(255, 255, 255))

        # Botão CTA visual no rodapé
        cta_y = H - 120
        draw.rounded_rectangle([52, cta_y, W - 52, cta_y + 72], radius=16, fill=(16, 185, 129))
        cta_label = f'CONFERIR OFERTA · {str(brand_name or "GARIMPO DE OFERTAS").upper()}'
        cb = draw.textbbox((0, 0), cta_label, font=font_cta)
        cw = cb[2] - cb[0]
        draw.text(((W - cw) // 2, cta_y + 18), cta_label, font=font_cta, fill=(15, 23, 42))

        digest = hashlib.md5(f'{format_type}|{clean_title}|{price_val}|{thumbnail_url}'.encode('utf-8')).hexdigest()[:12]
        out_base = Path(output_dir) if output_dir else Path(tempfile.gettempdir())
        out_base.mkdir(parents=True, exist_ok=True)
        out_path = out_base / f'{filename_prefix}_{format_type}_{digest}.png'
        canvas.save(str(out_path), format='PNG', optimize=True)
        return str(out_path)
    except Exception:
        logger.warning('Falha ao renderizar Pin vertical da oferta.', exc_info=True)
        return None


def _draw_dashed_rounded_rect(draw, box, radius, outline_color, width=3, dash_len=10, gap_len=7):
    """Desenha contorno tracejado elegante em torno de uma pílula (usado no selo de cupom)."""
    import math

    x0, y0, x1, y1 = box
    r = min(radius, (x1 - x0) // 2, (y1 - y0) // 2)
    pts = []

    def add_line(ax, ay, bx, by):
        dist = math.hypot(bx - ax, by - ay)
        steps = max(2, int(dist / 2))
        for i in range(steps):
            t = i / steps
            pts.append((ax + (bx - ax) * t, ay + (by - ay) * t))

    def add_arc(cx, cy, start_deg, end_deg):
        arc_len = abs(end_deg - start_deg) * math.pi / 180.0 * r
        steps = max(6, int(arc_len / 2))
        for i in range(steps):
            ang = math.radians(start_deg + (end_deg - start_deg) * (i / steps))
            pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))

    add_line(x0 + r, y0, x1 - r, y0)
    add_arc(x1 - r, y0 + r, -90, 0)
    add_line(x1, y0 + r, x1, y1 - r)
    add_arc(x1 - r, y1 - r, 0, 90)
    add_line(x1 - r, y1, x0 + r, y1)
    add_arc(x0 + r, y1 - r, 90, 180)
    add_line(x0, y1 - r, x0, y0 + r)
    add_arc(x0 + r, y0 + r, 180, 270)

    cycle = dash_len + gap_len
    acc = 0.0
    for i in range(len(pts)):
        p1 = pts[i]
        p2 = pts[(i + 1) % len(pts)]
        seg = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if (acc % cycle) < dash_len:
            draw.line([p1, p2], fill=outline_color, width=width)
        acc += seg


def generate_whatsapp_status_story(
    title,
    price,
    original_price=None,
    coupon='',
    thumbnail_url='',
    headline='Olha esse achadinho:',
    output_dir=None,
    filename_prefix='story',
):
    """
    Gera Story vertical 1080x1920 PNG no estilo Status/Stories do WhatsApp:
    - Fundo desfocado com as cores da própria foto do produto + escurecimento suave
    - Título superior "Olha esse achadinho:"
    - Card central quadrado arredondado com borda branca
    - Preço riscado ("de R$ ...") + preço destaque ("por R$ ...")
    - Pílula tracejada de cupom (quando houver)
    - Botão branco "VER OFERTA ↓" apontando para o link clicável na legenda do Status
    """
    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageOps
    except ImportError:
        logger.warning('Pillow não instalado; pulando geração de Story WhatsApp.')
        return None

    try:
        raw_bytes = _download_image_bytes(thumbnail_url)
        if not raw_bytes:
            return None
        prod_raw = Image.open(io.BytesIO(raw_bytes)).convert('RGBA')
    except Exception:
        logger.warning('Não foi possível baixar thumbnail para o Story WhatsApp: %s', thumbnail_url)
        return None

    try:
        W, H = 1080, 1920

        # 1. Fundo desfocado usando a própria imagem do produto
        prod_rgb_full = Image.new('RGB', prod_raw.size, (45, 45, 50))
        prod_rgb_full.paste(prod_raw, mask=prod_raw.split()[3])
        bg = ImageOps.fit(prod_rgb_full, (W, H), method=Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=64)).convert('RGBA')

        # Camada escura suave para garantir contraste perfeito do texto branco
        overlay = Image.new('RGBA', (W, H), (16, 16, 20, 128))
        canvas = Image.alpha_composite(bg, overlay)
        draw = ImageDraw.Draw(canvas)

        font_headline = _load_font(54, bold=True)
        font_old = _load_font(42, bold=False)
        font_now = _load_font(86, bold=True)
        font_coupon = _load_font(34, bold=True)
        font_cta = _load_font(42, bold=True)

        # 2. Título superior "Olha esse achadinho:"
        head_text = str(headline or 'Olha esse achadinho:').strip()
        hb = draw.textbbox((0, 0), head_text, font=font_headline)
        hw = hb[2] - hb[0]
        hx = (W - hw) // 2
        hy = 345
        draw.text((hx + 2, hy + 3), head_text, font=font_headline, fill=(0, 0, 0, 110))
        draw.text((hx, hy), head_text, font=font_headline, fill=(255, 255, 255, 255))

        # 3. Card central quadrado arredondado com borda branca
        card_size = 610
        card_radius = 48
        border_w = 10
        cx = (W - card_size) // 2
        cy = 445

        # Sombra suave atrás do card
        shadow_layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow_layer)
        sdraw.rounded_rectangle(
            [cx - 4, cy + 12, cx + card_size + 4, cy + card_size + 22],
            radius=card_radius + 4,
            fill=(0, 0, 0, 85),
        )
        shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=22))
        canvas = Image.alpha_composite(canvas, shadow_layer)
        draw = ImageDraw.Draw(canvas)

        # Conteúdo interno branco + foto do produto encaixada sem corte brusco
        inner_size = card_size - border_w * 2
        inner_box = Image.new('RGB', (inner_size, inner_size), (255, 255, 255))
        fitted = prod_raw.copy()
        fitted.thumbnail((inner_size - 28, inner_size - 28), Image.Resampling.LANCZOS)
        fx = (inner_size - fitted.width) // 2
        fy = (inner_size - fitted.height) // 2
        inner_box.paste(fitted, (fx, fy), mask=fitted.split()[3])

        # Máscara arredondada
        mask = Image.new('L', (inner_size, inner_size), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [0, 0, inner_size, inner_size],
            radius=max(12, card_radius - border_w),
            fill=255,
        )

        # Moldura branca externa
        draw.rounded_rectangle(
            [cx, cy, cx + card_size, cy + card_size],
            radius=card_radius,
            fill=(255, 255, 255, 255),
        )
        canvas.paste(inner_box.convert('RGBA'), (cx + border_w, cy + border_w), mask=mask)
        draw = ImageDraw.Draw(canvas)

        # 4. Preço riscado + Preço atual grande
        price_val = float(price)
        orig_val = float(original_price) if original_price else None
        cursor_y = cy + card_size + 34

        if orig_val and orig_val > price_val:
            old_text = f'de {_format_brl(orig_val)}'
            ob = draw.textbbox((0, 0), old_text, font=font_old)
            ow = ob[2] - ob[0]
            ox = (W - ow) // 2
            draw.text((ox, cursor_y), old_text, font=font_old, fill=(235, 238, 244, 235))
            ob_abs = draw.textbbox((ox, cursor_y), old_text, font=font_old)
            strike_y = (ob_abs[1] + ob_abs[3]) // 2 + 2
            draw.line(
                [(ob_abs[0] - 6, strike_y), (ob_abs[2] + 6, strike_y)],
                fill=(235, 238, 244, 235),
                width=4,
            )
            cursor_y += 52
        else:
            cursor_y += 14

        now_text = f'por {_format_brl(price_val)}'
        nb = draw.textbbox((0, 0), now_text, font=font_now)
        nw = nb[2] - nb[0]
        nx = (W - nw) // 2
        draw.text((nx + 2, cursor_y + 3), now_text, font=font_now, fill=(0, 0, 0, 115))
        draw.text((nx, cursor_y), now_text, font=font_now, fill=(255, 255, 255, 255))
        cursor_y += (nb[3] - nb[1]) + 34

        # 5. Pílula tracejada de cupom (opcional)
        clean_coupon = str(coupon or '').strip()
        if clean_coupon:
            cp_text = f'cupom {clean_coupon[:22]}'
            cb = draw.textbbox((0, 0), cp_text, font=font_coupon)
            cw = (cb[2] - cb[0]) + 76
            ch = (cb[3] - cb[1]) + 34
            cpx = (W - cw) // 2
            draw.rounded_rectangle(
                [cpx, cursor_y, cpx + cw, cursor_y + ch],
                radius=ch // 2,
                fill=(255, 255, 255, 32),
            )
            _draw_dashed_rounded_rect(
                draw,
                (cpx, cursor_y, cpx + cw, cursor_y + ch),
                radius=ch // 2,
                outline_color=(255, 255, 255, 225),
                width=3,
            )
            draw.text(
                (cpx + 38, cursor_y + 14),
                cp_text,
                font=font_coupon,
                fill=(255, 255, 255, 255),
            )
            cursor_y += ch + 30
        else:
            cursor_y += 14

        # 6. Botão branco arredondado "VER OFERTA ↓"
        btn_w, btn_h = 500, 102
        bx = (W - btn_w) // 2
        by = cursor_y
        draw.rounded_rectangle(
            [bx, by, bx + btn_w, by + btn_h],
            radius=btn_h // 2,
            fill=(255, 255, 255, 255),
        )
        cta_label = 'VER OFERTA'
        tb = draw.textbbox((0, 0), cta_label, font=font_cta)
        tw = tb[2] - tb[0]
        th = tb[3] - tb[1]
        arrow_space = 48
        total_inner_w = tw + arrow_space
        tx = bx + (btn_w - total_inner_w) // 2
        ty = by + (btn_h - th) // 2 - 4
        cta_blue = (37, 118, 210, 255)
        draw.text((tx, ty), cta_label, font=font_cta, fill=cta_blue)

        # Seta para baixo limpa (↓) desenhada vetorialmente
        ax = tx + tw + 30
        ay_top = by + 35
        ay_bot = by + 67
        draw.line([(ax, ay_top), (ax, ay_bot)], fill=cta_blue, width=6)
        draw.line([(ax - 12, ay_bot - 12), (ax, ay_bot)], fill=cta_blue, width=6)
        draw.line([(ax + 12, ay_bot - 12), (ax, ay_bot)], fill=cta_blue, width=6)

        clean_title = ' '.join(str(title or '').split())
        digest = hashlib.md5(f'wa_story|{clean_title}|{price_val}|{clean_coupon}|{thumbnail_url}'.encode('utf-8')).hexdigest()[:12]
        out_base = Path(output_dir) if output_dir else Path(tempfile.gettempdir())
        out_base.mkdir(parents=True, exist_ok=True)
        out_path = out_base / f'{filename_prefix}_{digest}.png'
        canvas.convert('RGB').save(str(out_path), format='PNG', optimize=True)
        return str(out_path)
    except Exception:
        logger.warning('Falha ao renderizar Story WhatsApp.', exc_info=True)
        return None


def export_daily_whatsapp_stories(limit=6):
    """
    Gera Stories 1080x1920 no estilo Status do WhatsApp para as melhores ofertas recentes (48h)
    e salva em backend/media/stories/AAAA-MM-DD/ junto com stories_manifest.json.
    """
    import json
    from datetime import timedelta
    from django.conf import settings
    from django.utils import timezone
    from .models import IncomingAffiliateOffer, IncomingOfferStatus
    from .monthly_stats import compute_site_offer_analysis, select_standout_offers

    today_key = timezone.localdate().isoformat()
    out_dir = Path(settings.BASE_DIR) / 'media' / 'stories' / today_key
    out_dir.mkdir(parents=True, exist_ok=True)

    cutoff = timezone.now() - timedelta(hours=48)
    base_qs = IncomingAffiliateOffer.objects.filter(
        status=IncomingOfferStatus.PUBLISHED,
        product__isnull=False,
        published_at__gte=cutoff,
    )
    if not base_qs.exists():
        base_qs = IncomingAffiliateOffer.objects.filter(
            status=IncomingOfferStatus.PUBLISHED,
            product__isnull=False,
        )

    site_analysis = compute_site_offer_analysis()
    standouts = select_standout_offers(base_qs, site_analysis=site_analysis, limit=max(1, int(limit)))

    vitrine_base = (getattr(settings, 'AFFILIATE_BOT_VITRINE_BASE_URL', '') or '').strip().rstrip('/')
    items = []
    for idx, offer in enumerate(standouts, 1):
        img_path = generate_whatsapp_status_story(
            title=offer.get('title') or '',
            price=offer.get('price') or 0,
            original_price=offer.get('original_price'),
            coupon=offer.get('coupon') or '',
            thumbnail_url=offer.get('thumbnail') or '',
            output_dir=out_dir,
            filename_prefix=f'{idx:02d}_story_{offer.get("id")}',
        )
        if not img_path:
            continue
        filename = Path(img_path).name
        affiliate_url = (offer.get('affiliate_url') or '').strip()
        vitrine_url = f'{vitrine_base}/oferta/{offer.get("id")}' if vitrine_base else ''
        # Usa link curto de afiliado se for curto (ex.: meli.la / s.shopee.com.br), senão link da vitrine
        preferred_link = affiliate_url if (affiliate_url and len(affiliate_url) <= 45) else (vitrine_url or affiliate_url)
        items.append({
            'offer_id': str(offer.get('id') or ''),
            'title': offer.get('title') or '',
            'store': offer.get('store_label') or offer.get('store') or '',
            'price': offer.get('price') or 0,
            'original_price': offer.get('original_price'),
            'discount_pct': offer.get('discount_pct') or 0,
            'coupon': offer.get('coupon') or '',
            'link': preferred_link,
            'filename': filename,
            'image_url': f'/media/stories/{today_key}/{filename}',
            'file_path': img_path,
        })

    manifest_path = out_dir / 'stories_manifest.json'
    manifest_path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding='utf-8')

    links_lines = []
    for idx, item in enumerate(items, 1):
        links_lines.append(f'=== Story {idx:02d} ({item["filename"]}) ===')
        links_lines.append(item['link'] or '')
        links_lines.append(f'Produto: {item["title"]}')
        links_lines.append(f'Preço: {_format_brl(item["price"])}')
        if item.get('coupon'):
            links_lines.append(f'Cupom: {item["coupon"]}')
        links_lines.append('')
    links_txt_path = out_dir / 'stories_links.txt'
    links_txt_path.write_text('\n'.join(links_lines).strip() + '\n', encoding='utf-8')

    return {
        'date': today_key,
        'generated': len(items),
        'output_dir': str(out_dir),
        'links_file': str(links_txt_path),
        'items': items,
    }


def send_whatsapp_stories_to_group(target_group='Estudos wilson', offer_ids=None, date_key=None):
    """
    Envia os Stories PNG gerados (com o link da oferta na legenda) para um grupo
    específico do WhatsApp Web usando o Chrome de automação (127.0.0.1:9222).
    """
    import json
    import time
    from django.conf import settings
    from django.utils import timezone
    from .affiliate_watcher import (
        AffiliateAutomationError,
        _current_group_name,
        _dismiss_whatsapp_media_overlay,
        _is_group_match,
        _is_whatsapp_tab,
        _try_send_visual_card_in_whatsapp,
        disconnect_automation_browser,
        open_automation_browser,
        open_whatsapp_group,
    )

    group_name = (target_group or '').strip()
    if not group_name:
        raise AffiliateAutomationError('Informe o nome do grupo de destino no WhatsApp.')

    day_key = (date_key or timezone.localdate().isoformat()).strip()
    manifest_path = Path(settings.BASE_DIR) / 'media' / 'stories' / day_key / 'stories_manifest.json'
    if not manifest_path.exists():
        raise AffiliateAutomationError(
            f'Nenhum Story encontrado para {day_key}. Gere os Stories antes de enviar.'
        )

    items = json.loads(manifest_path.read_text(encoding='utf-8')) or []
    if offer_ids:
        wanted = {str(x).strip() for x in offer_ids if str(x).strip()}
        items = [
            it for it in items
            if str(it.get('offer_id') or '').strip() in wanted
            or str(it.get('filename') or '').strip() in wanted
        ]

    if not items:
        raise AffiliateAutomationError('Nenhum Story correspondente encontrado para envio.')

    browser = None
    sent = []
    failed = []
    try:
        browser = open_automation_browser()
        whatsapp_tab = next(
            (h for h in browser.window_handles if _is_whatsapp_tab(browser, h)),
            None,
        )
        if not whatsapp_tab:
            raise AffiliateAutomationError(
                'Aba do WhatsApp Web não encontrada no Chrome de depuração (127.0.0.1:9222).'
            )

        browser.switch_to.window(whatsapp_tab)
        _dismiss_whatsapp_media_overlay(browser)
        open_whatsapp_group(browser, group_name)
        opened = _current_group_name(browser)
        if not _is_group_match(opened, group_name):
            raise AffiliateAutomationError(
                f'Grupo “{group_name}” não pôde ser confirmado no WhatsApp (aberto: “{opened}”).'
            )

        for item in items:
            file_path = item.get('file_path') or str(
                Path(settings.BASE_DIR) / 'media' / 'stories' / day_key / (item.get('filename') or '')
            )
            link = (item.get('link') or '').strip()
            if not file_path or not Path(file_path).exists():
                failed.append({'offer_id': item.get('offer_id'), 'error': 'Arquivo PNG não encontrado.'})
                continue
            if not link:
                failed.append({'offer_id': item.get('offer_id'), 'error': 'Oferta sem link salvo.'})
                continue

            ok = _try_send_visual_card_in_whatsapp(
                browser,
                file_path,
                link,
                required_url=link,
            )
            if ok:
                sent.append({
                    'offer_id': item.get('offer_id'),
                    'filename': item.get('filename'),
                    'title': item.get('title'),
                    'link': link,
                })
                time.sleep(1.5)
            else:
                failed.append({
                    'offer_id': item.get('offer_id'),
                    'filename': item.get('filename'),
                    'error': 'Falha ao enviar imagem com legenda no WhatsApp Web.',
                })

        return {
            'target_group': opened or group_name,
            'date': day_key,
            'sent_count': len(sent),
            'failed_count': len(failed),
            'sent': sent,
            'failed': failed,
        }
    finally:
        disconnect_automation_browser(browser)
