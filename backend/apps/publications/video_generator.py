"""
Gerador automático de Vídeos Curtos verticais (1080x1920 MP4, H.264) para
TikTok, Instagram Reels, YouTube Shorts e Status do WhatsApp.
Usa Pillow + FFmpeg (via imageio-ffmpeg ou ffmpeg do sistema), custo R$ 0.
"""

import hashlib
import io
import json
import logging
import random
import shutil
import subprocess
import textwrap
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from .card_generator import _download_image_bytes, _format_brl, _load_font
from .vitrine_sync import build_vitrine_offer_url, build_vitrine_offers_payload

logger = logging.getLogger(__name__)

VIRAL_HOOKS = [
    'OLHA ESSE DESCONTO HOJE!',
    'ACHEI MUITO ABAIXO DO PREÇO!',
    'OFERTA RELÂMPAGO VERIFICADA!',
    'ESSE PREÇO NÃO VAI DURAR!',
]


def _get_ffmpeg_executable():
    sys_ffmpeg = shutil.which('ffmpeg')
    if sys_ffmpeg:
        return sys_ffmpeg
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def generate_short_offer_video(
    title,
    price,
    original_price=None,
    discount_pct=0,
    store_label='',
    thumbnail_url='',
    coupon='',
    brand_name='GARIMPO DE OFERTAS',
    output_dir=None,
    filename_prefix='short',
    duration_sec=8.0,
    fps=20,
):
    """
    Gera um vídeo MP4 vertical 1080x1920 (~8s) com zoom suave no produto,
    gancho viral no topo, revelação do preço/economia e CTA de engajamento.
    """
    ffmpeg_exe = _get_ffmpeg_executable()
    if not ffmpeg_exe:
        logger.warning('FFmpeg não encontrado (instale imageio-ffmpeg); pulando geração de vídeo.')
        return None

    try:
        from PIL import Image, ImageDraw
    except ImportError:
        logger.warning('Pillow não instalado; pulando geração de vídeo.')
        return None

    try:
        raw_bytes = _download_image_bytes(thumbnail_url)
        if not raw_bytes:
            return None
        prod_src = Image.open(io.BytesIO(raw_bytes)).convert('RGBA')
    except Exception:
        logger.warning('Não foi possível baixar imagem para vídeo curto: %s', thumbnail_url)
        return None

    W, H = 1080, 1920
    TOP_H = 1040
    total_frames = int(duration_sec * fps)

    price_val = float(price)
    orig_val = float(original_price) if original_price else None
    calc_discount = int(discount_pct or 0)
    if not calc_discount and orig_val and orig_val > price_val > 0:
        calc_discount = round(((orig_val - price_val) / orig_val) * 100)
    savings = (orig_val - price_val) if (orig_val and orig_val > price_val) else 0

    clean_title = ' '.join(str(title or '').split())
    wrapped = textwrap.wrap(clean_title, width=32)[:3]
    if len(wrapped) == 3 and len(clean_title) > 96:
        wrapped[2] = wrapped[2].rstrip(' .,;:-') + '...'

    hook_text = (
        f'BAIXOU {calc_discount}% HOJE!' if calc_discount >= 45 else random.choice(VIRAL_HOOKS)
    )

    font_hook = _load_font(44, bold=True)
    font_badge = _load_font(42, bold=True)
    font_store = _load_font(30, bold=True)
    font_title = _load_font(44, bold=True)
    font_old = _load_font(38, bold=False)
    font_now = _load_font(96, bold=True)
    font_save = _load_font(34, bold=True)
    font_cta = _load_font(34, bold=True)
    font_cta_sub = _load_font(26, bold=True)

    digest = hashlib.md5(f'video|{clean_title}|{price_val}|{thumbnail_url}'.encode('utf-8')).hexdigest()[:12]
    out_base = Path(output_dir) if output_dir else Path(settings.BASE_DIR) / 'media' / 'videos'
    out_base.mkdir(parents=True, exist_ok=True)
    out_path = out_base / f'{filename_prefix}_{digest}.mp4'

    cmd = [
        ffmpeg_exe,
        '-y',
        '-f', 'rawvideo',
        '-vcodec', 'rawvideo',
        '-s', f'{W}x{H}',
        '-pix_fmt', 'rgb24',
        '-r', str(fps),
        '-i', '-',
        '-an',
        '-vcodec', 'libx264',
        '-pix_fmt', 'yuv420p',
        '-preset', 'veryfast',
        '-crf', '23',
        '-movflags', '+faststart',
        str(out_path),
    ]

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    try:
        # Pré-renderiza o bloco inferior fixo (para alta velocidade de encoding)
        bottom_panel = Image.new('RGB', (W, H - TOP_H), (15, 23, 42))
        bdraw = ImageDraw.Draw(bottom_panel)
        bdraw.rectangle([0, 0, W, 10], fill=(16, 185, 129))

        ty = 48
        for line in wrapped:
            bdraw.text((54, ty), line, font=font_title, fill=(248, 250, 252))
            ty += 56

        price_y = ty + 28
        if orig_val and orig_val > price_val:
            old_text = f'De {_format_brl(orig_val)}'
            bdraw.text((54, price_y), old_text, font=font_old, fill=(148, 163, 184))
            ob = bdraw.textbbox((54, price_y), old_text, font=font_old)
            mid_y = (ob[1] + ob[3]) // 2 + 2
            bdraw.line([(ob[0], mid_y), (ob[2], mid_y)], fill=(148, 163, 184), width=4)
            price_y += 50

        bdraw.text((54, price_y), _format_brl(price_val), font=font_now, fill=(52, 211, 153))

        pill_x = 54
        pill_y = price_y + 126
        if savings >= 5:
            save_text = f'Economize {_format_brl(savings)}'
            sb = bdraw.textbbox((0, 0), save_text, font=font_save)
            sw = (sb[2] - sb[0]) + 38
            sh = (sb[3] - sb[1]) + 22
            bdraw.rounded_rectangle([pill_x, pill_y, pill_x + sw, pill_y + sh], radius=14, fill=(6, 95, 70))
            bdraw.text((pill_x + 19, pill_y + 8), save_text, font=font_save, fill=(209, 250, 229))
            pill_x += sw + 18

        if coupon:
            cp_text = f'CUPOM: {str(coupon).strip()[:16]}'
            cb = bdraw.textbbox((0, 0), cp_text, font=font_save)
            cw = (cb[2] - cb[0]) + 38
            ch = (cb[3] - cb[1]) + 22
            bdraw.rounded_rectangle([pill_x, pill_y, pill_x + cw, pill_y + ch], radius=14, fill=(234, 88, 12))
            bdraw.text((pill_x + 19, pill_y + 8), cp_text, font=font_save, fill=(255, 255, 255))

        for frame_idx in range(total_frames):
            progress = frame_idx / max(1, total_frames - 1)
            sec = frame_idx / float(fps)

            canvas = Image.new('RGB', (W, H), (255, 255, 255))
            draw = ImageDraw.Draw(canvas)

            # Zoom suave (Ken Burns 1.00 -> 1.12) na imagem do produto
            scale = 1.0 + (0.12 * progress)
            target_box_w = int(820 * scale)
            target_box_h = int(660 * scale)
            img_copy = prod_src.copy()
            img_copy.thumbnail((target_box_w, target_box_h), Image.Resampling.BILINEAR)
            bg_paste = Image.new('RGB', img_copy.size, (255, 255, 255))
            bg_paste.paste(img_copy, mask=img_copy.split()[3] if img_copy.mode == 'RGBA' else None)
            px = (W - img_copy.width) // 2
            py = 250 + (720 - img_copy.height) // 2
            canvas.paste(bg_paste, (px, py))

            # Faixa superior com gancho viral (prende atenção nos 2 primeiros segundos)
            draw.rectangle([0, 0, W, 136], fill=(15, 23, 42))
            hb = draw.textbbox((0, 0), hook_text, font=font_hook)
            hw = hb[2] - hb[0]
            draw.text(((W - hw) // 2, 42), hook_text, font=font_hook, fill=(250, 204, 21))

            # Selo de desconto + loja abaixo da faixa do gancho
            if calc_discount > 0:
                pulse = 4 if (frame_idx // 8) % 2 == 0 else 0
                badge_text = f'-{calc_discount}% OFF'
                bbox = draw.textbbox((0, 0), badge_text, font=font_badge)
                bw = (bbox[2] - bbox[0]) + 52 + pulse
                bh = (bbox[3] - bbox[1]) + 28
                draw.rounded_rectangle([42, 162, 42 + bw, 162 + bh], radius=16, fill=(220, 38, 38))
                draw.text((42 + 26, 162 + 10), badge_text, font=font_badge, fill=(255, 255, 255))

            if store_label:
                st_text = str(store_label).strip()
                bbox = draw.textbbox((0, 0), st_text, font=font_store)
                sw = (bbox[2] - bbox[0]) + 44
                sh = (bbox[3] - bbox[1]) + 24
                sx = W - 42 - sw
                draw.rounded_rectangle([sx, 168, sx + sw, 168 + sh], radius=14, fill=(15, 23, 42))
                draw.text((sx + 22, 168 + 10), st_text, font=font_store, fill=(255, 255, 255))

            # Cola o bloco inferior com informações da oferta
            canvas.paste(bottom_panel, (0, TOP_H))

            # Barra CTA animada no rodapé (muda para CTA de comentário nos últimos 2.5s)
            cta_y = H - 185
            if sec >= (duration_sec - 2.6):
                cta_bg = (250, 204, 21)
                cta_fg = (15, 23, 42)
                cta_main = 'COMENTA "QUERO" OU LINK NA BIO!'
                cta_sub = f'GRUPO VIP GRÁTIS · {str(brand_name or "GARIMPO DE OFERTAS").upper()}'
            else:
                cta_bg = (16, 185, 129)
                cta_fg = (15, 23, 42)
                cta_main = 'LINK NA BIO · OFERTA VERIFICADA'
                cta_sub = f'SALVE O VÍDEO PARA NÃO PERDER · {str(brand_name or "GARIMPO DE OFERTAS").upper()}'

            draw.rounded_rectangle([54, cta_y, W - 54, cta_y + 124], radius=20, fill=cta_bg)
            mb = draw.textbbox((0, 0), cta_main, font=font_cta)
            mw = mb[2] - mb[0]
            draw.text(((W - mw) // 2, cta_y + 20), cta_main, font=font_cta, fill=cta_fg)
            sb2 = draw.textbbox((0, 0), cta_sub, font=font_cta_sub)
            sw2 = sb2[2] - sb2[0]
            draw.text(((W - sw2) // 2, cta_y + 72), cta_sub, font=font_cta_sub, fill=cta_fg)

            proc.stdin.write(canvas.tobytes())

        proc.stdin.close()
        stderr_out = proc.stderr.read().decode('utf-8', errors='replace')
        ret = proc.wait(timeout=60)
        if ret != 0 or not out_path.exists():
            logger.warning('FFmpeg retornou erro %s: %s', ret, stderr_out[-400:])
            return None
        return str(out_path)
    except Exception:
        logger.warning('Falha ao gerar vídeo curto da oferta.', exc_info=True)
        try:
            proc.kill()
        except Exception:
            pass
        return None


def export_daily_short_videos(limit=3):
    """
    Gera vídeos curtos 1080x1920 MP4 das Top Ofertas ativas (featured_deals + maiores descontos)
    em backend/media/videos/YYYY-MM-DD/ com legenda pronta para TikTok, Reels e Shorts.
    """
    payload = build_vitrine_offers_payload(max_age_hours=48, limit=60)
    offers = payload.get('offers') or []
    featured = payload.get('featured_deals') or []

    # Começa pelas featured_deals (Top Ofertas do Dia) e completa com maiores descontos
    seen = set()
    candidates = []
    for item in [*featured, *sorted(offers, key=lambda o: o.get('discount_pct', 0), reverse=True)]:
        oid = str(item.get('id') or '')
        if not oid or oid in seen or not item.get('thumbnail'):
            continue
        seen.add(oid)
        candidates.append(item)
        if len(candidates) >= limit:
            break

    today_str = timezone.localdate().isoformat()
    out_dir = Path(settings.BASE_DIR) / 'media' / 'videos' / today_str
    out_dir.mkdir(parents=True, exist_ok=True)
    brand = getattr(settings, 'AFFILIATE_BOT_VIP_GROUP_NAME', 'GARIMPO DE OFERTAS')
    base_url = (getattr(settings, 'AFFILIATE_BOT_VITRINE_BASE_URL', '') or '').strip().rstrip('/')
    vip_url = f'{base_url}/vip' if base_url else payload.get('vip_invite_link', '')

    manifest = []
    for idx, offer in enumerate(candidates, 1):
        offer_url = build_vitrine_offer_url(offer['id']) or offer.get('affiliate_url', '')
        mp4_path = generate_short_offer_video(
            title=offer['title'],
            price=offer['price'],
            original_price=offer.get('original_price'),
            discount_pct=offer.get('discount_pct', 0),
            store_label=offer.get('store_label', ''),
            thumbnail_url=offer.get('thumbnail', ''),
            coupon=offer.get('coupon', ''),
            brand_name=brand,
            output_dir=out_dir,
            filename_prefix=f'{idx:02d}_short_{offer["id"]}',
        )
        if not mp4_path:
            continue

        disc = offer.get('discount_pct', 0)
        price_str = _format_brl(offer['price'])
        caption = (
            f'🚨 {disc}% OFF! {offer["title"]} por {price_str} na {offer.get("store_label", "")}!\n'
            f'Comenta "QUERO" ou clica no link da bio para entrar no Grupo VIP grátis ({vip_url}) 👇\n'
            f'#achadinhos #ofertas #promocao #desconto #garimpodeofertas #compras #shopee #mercadolivre'
        )
        manifest.append({
            'offer_id': offer['id'],
            'store': offer.get('store_label', ''),
            'discount_pct': disc,
            'mp4_path': mp4_path,
            'vitrine_url': offer_url,
            'vip_url': vip_url,
            'caption': caption,
        })

    manifest_path = out_dir / 'videos_manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return {
        'generated': len(manifest),
        'output_dir': str(out_dir),
        'manifest_path': str(manifest_path),
        'items': manifest,
    }
