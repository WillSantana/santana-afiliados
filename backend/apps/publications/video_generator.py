"""
Gerador automático de Vídeos Curtos verticais (1080x1920 MP4, H.264 + AAC) para
YouTube Shorts, TikTok, Instagram Reels e Status do WhatsApp.
- Visual moderno em 3 atos (Gancho/Curiosidade -> Revelação do Preço -> Pergunta/CTA)
- Narração neural PT-BR gratuita via edge-tts (com fallback seguro)
- Anti-duplicação entre dias (14 dias) e curadoria orientada a engajamento real
"""

import asyncio
import hashlib
import io
import json
import logging
import random
import re
import shutil
import subprocess
import tempfile
import textwrap
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from .affiliate_watcher import _is_known_brand_title, _is_vip_blocked_niche_title
from .card_generator import _download_image_bytes, _format_brl, _load_font
from .vitrine_sync import build_vitrine_offer_url, build_vitrine_offers_payload

logger = logging.getLogger(__name__)

VIRAL_HOOKS = [
    'ESPERA VER ESSE PREÇO 😱',
    'OLHA ESSE ACHADINHO HOJE 👀',
    'NÃO COMPRA ANTES DE VER ISSO!',
    'BAIXOU MUITO AGORA 🔥',
    'ESSE PREÇO TÁ SURREAL 👇',
]

PT_BR_VOICES = [
    'pt-BR-AntonioNeural',
    'pt-BR-FranciscaNeural',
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


def _clean_short_product_name(title, max_len=52):
    text = ' '.join(str(title or '').split())
    text = re.sub(r'\[[^\]]*\]|\([^\)]*\)', '', text)
    text = ' '.join(text.split())
    if len(text) <= max_len:
        return text
    cut = text[:max_len].rsplit(' ', 1)[0].rstrip(' .,;:-/')
    return cut or text[:max_len]


def _price_spoken(val):
    v = float(val or 0)
    reais = int(v)
    cents = int(round((v - reais) * 100))
    if cents > 0:
        return f'{reais} reais e {cents} centavos'
    return f'{reais} reais'


def _store_prep(store_label):
    s = (store_label or '').strip()
    if not s:
        return ''
    prep = 'no' if s.lower().startswith(('mercado livre', 'tiktok')) else 'na'
    return f'{prep} {s}'


def _build_voiceover_script(title, price, original_price=None, store_label='', coupon=''):
    short_name = _clean_short_product_name(title, max_len=46)
    price_val = float(price or 0)
    orig_val = float(original_price) if original_price else None
    savings = (orig_val - price_val) if (orig_val and orig_val > price_val) else 0
    store_txt = f' {_store_prep(store_label)}' if store_label else ''

    openings = [
        f'Olha esse achadinho que eu encontrei hoje{store_txt}!',
        f'Espera só para ver o preço disso{store_txt}!',
        f'Você não vai acreditar nesse desconto de hoje{store_txt}!',
    ]
    hook = random.choice(openings)

    if orig_val and savings >= 10:
        middle = (
            f'{short_name}, de {_price_spoken(orig_val)}, '
            f'caiu para apenas {_price_spoken(price_val)}!'
        )
    else:
        middle = f'{short_name}, saindo por apenas {_price_spoken(price_val)}!'

    coupon_part = f' E ainda tem cupom {coupon} ativo!' if coupon else ''
    cta = random.choice([
        'Você pagaria esse valor? Comenta aqui embaixo e entra no grupo VIP pelo link na descrição!',
        'Vale a pena ou não? Comenta QUERO aqui embaixo que o link tá na descrição!',
    ])
    return f'{hook} {middle}{coupon_part} {cta}'


def _probe_audio_duration(ffmpeg_exe, audio_path):
    try:
        proc = subprocess.run(
            [ffmpeg_exe, '-i', str(audio_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
        )
        stderr_txt = proc.stderr.decode('utf-8', errors='replace')
        match = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', stderr_txt)
        if match:
            h, m, s = int(match.group(1)), int(match.group(2)), float(match.group(3))
            return h * 3600 + m * 60 + s
    except Exception:
        pass
    return 0.0


def _generate_voiceover_mp3(script_text, out_mp3_path, rate='+12%'):
    """Gera narração neural em PT-BR com edge-tts (custo zero)."""
    try:
        import edge_tts

        voice = random.choice(PT_BR_VOICES)

        async def _run():
            comm = edge_tts.Communicate(script_text, voice=voice, rate=rate)
            await comm.save(str(out_mp3_path))

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop and loop.is_running():
            # Caso já exista event loop ativo, executa em thread isolada
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(lambda: asyncio.run(_run())).result(timeout=30)
        else:
            asyncio.run(_run())

        return out_mp3_path.exists() and out_mp3_path.stat().st_size > 1000
    except Exception as exc:
        logger.warning('Falha ao gerar narração edge-tts (seguindo sem voz): %s', exc)
        return False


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
    duration_sec=9.5,
    fps=20,
    enable_voice=True,
):
    """
    Gera um vídeo MP4 vertical 1080x1920 (~9-12s) em 3 atos com:
    - Fundo desfocado com as cores do produto + barra de progresso animada
    - Ato 1 (0-2.6s): Gancho de curiosidade + foto com zoom (sem revelar o preço ainda)
    - Ato 2 (2.6s-fim): Revelação do preço riscado -> preço novo gigante + economia + cupom
    - Ato 3 (últimos 3.0s): Pergunta de engajamento para comentários + CTA Grupo VIP
    - Narração neural PT-BR (edge-tts) sincronizada com a duração do vídeo
    """
    ffmpeg_exe = _get_ffmpeg_executable()
    if not ffmpeg_exe:
        logger.warning('FFmpeg não encontrado (instale imageio-ffmpeg); pulando geração de vídeo.')
        return None

    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageOps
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
    price_val = float(price)
    orig_val = float(original_price) if original_price else None
    calc_discount = int(discount_pct or 0)
    if not calc_discount and orig_val and orig_val > price_val > 0:
        calc_discount = round(((orig_val - price_val) / orig_val) * 100)
    savings = (orig_val - price_val) if (orig_val and orig_val > price_val) else 0

    clean_title = ' '.join(str(title or '').split())
    short_display = _clean_short_product_name(clean_title, max_len=74)
    wrapped = textwrap.wrap(short_display, width=30)[:2]
    if len(wrapped) == 2 and len(short_display) > 60:
        wrapped[1] = wrapped[1].rstrip(' .,;:-') + '...'

    # Gera narração PT-BR e sincroniza a duração do vídeo
    tmp_audio = None
    has_audio = False
    if enable_voice:
        try:
            tmp_dir = Path(tempfile.gettempdir()) / 'santana_shorts_tts'
            tmp_dir.mkdir(parents=True, exist_ok=True)
            audio_digest = hashlib.md5(f'tts|{clean_title}|{price_val}'.encode('utf-8')).hexdigest()[:10]
            tmp_audio = tmp_dir / f'voice_{audio_digest}.mp3'
            script = _build_voiceover_script(
                title=clean_title,
                price=price_val,
                original_price=orig_val,
                store_label=store_label,
                coupon=coupon,
            )
            if _generate_voiceover_mp3(script, tmp_audio):
                audio_dur = _probe_audio_duration(ffmpeg_exe, tmp_audio)
                if audio_dur > 2.0:
                    duration_sec = max(8.5, min(16.0, audio_dur + 0.55))
                    has_audio = True
        except Exception:
            has_audio = False

    total_frames = int(duration_sec * fps)
    reveal_at = 2.5
    cta_at = max(reveal_at + 2.5, duration_sec - 3.0)

    hook_text = random.choice(VIRAL_HOOKS)
    font_hook = _load_font(46, bold=True)
    font_badge = _load_font(40, bold=True)
    font_store = _load_font(30, bold=True)
    font_title = _load_font(44, bold=True)
    font_tease = _load_font(44, bold=True)
    font_old = _load_font(42, bold=False)
    font_now = _load_font(104, bold=True)
    font_save = _load_font(34, bold=True)
    font_cta = _load_font(34, bold=True)
    font_cta_sub = _load_font(26, bold=True)

    digest = hashlib.md5(f'video_v2|{clean_title}|{price_val}|{thumbnail_url}'.encode('utf-8')).hexdigest()[:12]
    out_base = Path(output_dir) if output_dir else Path(settings.BASE_DIR) / 'media' / 'videos'
    out_base.mkdir(parents=True, exist_ok=True)
    out_path = out_base / f'{filename_prefix}_{digest}.mp4'

    # Pré-renderiza o fundo desfocado elegante com as cores do produto
    prod_rgb_full = Image.new('RGB', prod_src.size, (32, 36, 48))
    prod_rgb_full.paste(prod_src, mask=prod_src.split()[3])
    bg_blur = ImageOps.fit(prod_rgb_full, (W, H), method=Image.Resampling.LANCZOS)
    bg_blur = bg_blur.filter(ImageFilter.GaussianBlur(radius=58)).convert('RGBA')
    bg_overlay = Image.new('RGBA', (W, H), (12, 16, 28, 165))
    base_bg = Image.alpha_composite(bg_blur, bg_overlay).convert('RGB')

    # Pré-renderiza a máscara do card central arredondado do produto
    card_size = 640
    card_radius = 44
    border_w = 10
    inner_size = card_size - border_w * 2
    cx = (W - card_size) // 2
    cy = 250
    card_mask = Image.new('L', (inner_size, inner_size), 0)
    ImageDraw.Draw(card_mask).rounded_rectangle(
        [0, 0, inner_size, inner_size],
        radius=max(12, card_radius - border_w),
        fill=255,
    )

    cmd = [
        ffmpeg_exe,
        '-y',
        '-loglevel', 'error',
        '-f', 'rawvideo',
        '-vcodec', 'rawvideo',
        '-s', f'{W}x{H}',
        '-pix_fmt', 'rgb24',
        '-r', str(fps),
        '-i', '-',
    ]
    if has_audio and tmp_audio and tmp_audio.exists():
        cmd += [
            '-i', str(tmp_audio),
            '-c:a', 'aac',
            '-b:a', '128k',
            '-shortest',
        ]
    else:
        cmd += ['-an']

    cmd += [
        '-vcodec', 'libx264',
        '-pix_fmt', 'yuv420p',
        '-preset', 'veryfast',
        '-crf', '22',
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
        price_short_int = f'R$ {int(round(price_val))}'
        for frame_idx in range(total_frames):
            progress = frame_idx / max(1, total_frames - 1)
            sec = frame_idx / float(fps)

            canvas = base_bg.copy()
            draw = ImageDraw.Draw(canvas)

            # Barra de progresso animada no topo (aumenta retenção)
            draw.rectangle([0, 0, W, 14], fill=(30, 41, 59))
            draw.rectangle([0, 0, int(W * progress), 14], fill=(250, 204, 21))

            # Gancho superior centralizado com pílula vibrante
            hb = draw.textbbox((0, 0), hook_text, font=font_hook)
            hw = hb[2] - hb[0]
            hh = hb[3] - hb[1]
            pill_w = min(W - 80, hw + 76)
            pill_x = (W - pill_w) // 2
            pill_y = 66
            draw.rounded_rectangle([pill_x, pill_y, pill_x + pill_w, pill_y + hh + 42], radius=24, fill=(250, 204, 21))
            draw.text(((W - hw) // 2, pill_y + 18), hook_text, font=font_hook, fill=(15, 23, 42))

            # Card central do produto com zoom dinâmico (1.00 -> 1.14)
            draw.rounded_rectangle([cx, cy, cx + card_size, cy + card_size], radius=card_radius, fill=(255, 255, 255))
            inner_box = Image.new('RGB', (inner_size, inner_size), (255, 255, 255))
            scale = 1.0 + (0.14 * progress)
            zoom_dim = int((inner_size - 28) * scale)
            img_copy = prod_src.copy()
            img_copy.thumbnail((zoom_dim, zoom_dim), Image.Resampling.BILINEAR)
            fx = (inner_size - img_copy.width) // 2
            fy = (inner_size - img_copy.height) // 2
            inner_box.paste(img_copy, (fx, fy), mask=img_copy.split()[3])
            canvas.paste(inner_box, (cx + border_w, cy + border_w), mask=card_mask)
            draw = ImageDraw.Draw(canvas)

            # Selo da loja no canto superior direito do card
            if store_label:
                st_text = str(store_label).strip().upper()
                sb = draw.textbbox((0, 0), st_text, font=font_store)
                sw = (sb[2] - sb[0]) + 36
                sh = (sb[3] - sb[1]) + 20
                sx = cx + card_size - sw - 20
                sy = cy + 20
                draw.rounded_rectangle([sx, sy, sx + sw, sy + sh], radius=14, fill=(15, 23, 42))
                draw.text((sx + 18, sy + 8), st_text, font=font_store, fill=(255, 255, 255))

            # Selo % OFF (entra junto com a revelação do preço no Ato 2)
            if calc_discount > 0 and sec >= reveal_at:
                pulse = 6 if (frame_idx // 6) % 2 == 0 else 0
                badge_text = f'-{calc_discount}% OFF'
                bb = draw.textbbox((0, 0), badge_text, font=font_badge)
                bw = (bb[2] - bb[0]) + 44 + pulse
                bh = (bb[3] - bb[1]) + 24
                draw.rounded_rectangle([cx + 20, cy + 20, cx + 20 + bw, cy + 20 + bh], radius=16, fill=(220, 38, 38))
                draw.text((cx + 42, cy + 30), badge_text, font=font_badge, fill=(255, 255, 255))

            # Título do produto centralizado abaixo do card
            ty = cy + card_size + 38
            for line in wrapped:
                lb = draw.textbbox((0, 0), line, font=font_title)
                lw = lb[2] - lb[0]
                draw.text(((W - lw) // 2 + 2, ty + 2), line, font=font_title, fill=(0, 0, 0))
                draw.text(((W - lw) // 2, ty), line, font=font_title, fill=(248, 250, 252))
                ty += 56

            # ATO 1 (antes de 2.5s): Curiosidade — segura a revelação do preço!
            price_area_y = ty + 34
            if sec < reveal_at:
                countdown = max(1, int(reveal_at - sec) + 1)
                tease_text = f'REVELANDO O PREÇO EM {countdown}...'
                tb = draw.textbbox((0, 0), tease_text, font=font_tease)
                tw = tb[2] - tb[0]
                th = tb[3] - tb[1]
                bx = (W - (tw + 80)) // 2
                draw.rounded_rectangle(
                    [bx, price_area_y + 24, bx + tw + 80, price_area_y + 24 + th + 48],
                    radius=26,
                    fill=(30, 41, 59),
                    outline=(250, 204, 21),
                    width=4,
                )
                draw.text(((W - tw) // 2, price_area_y + 46), tease_text, font=font_tease, fill=(250, 204, 21))
            else:
                # ATO 2: Revelação do preço riscado + preço destaque + economia/cupom
                cur_y = price_area_y
                if orig_val and orig_val > price_val:
                    old_text = f'de {_format_brl(orig_val)}'
                    ob = draw.textbbox((0, 0), old_text, font=font_old)
                    ow = ob[2] - ob[0]
                    ox = (W - ow) // 2
                    draw.text((ox, cur_y), old_text, font=font_old, fill=(203, 213, 225))
                    ob_abs = draw.textbbox((ox, cur_y), old_text, font=font_old)
                    mid_y = (ob_abs[1] + ob_abs[3]) // 2 + 2
                    draw.line([(ob_abs[0] - 6, mid_y), (ob_abs[2] + 6, mid_y)], fill=(248, 113, 113), width=5)
                    cur_y += 56

                now_text = f'por {_format_brl(price_val)}'
                nb = draw.textbbox((0, 0), now_text, font=font_now)
                nw = nb[2] - nb[0]
                nx = (W - nw) // 2
                draw.text((nx + 3, cur_y + 4), now_text, font=font_now, fill=(0, 0, 0))
                draw.text((nx, cur_y), now_text, font=font_now, fill=(52, 211, 153))
                cur_y += (nb[3] - nb[1]) + 34

                # Pílulas de economia e cupom centralizadas
                pills = []
                if savings >= 5:
                    pills.append((f'Economize {_format_brl(savings)}', (6, 95, 70), (209, 250, 229)))
                if coupon:
                    pills.append((f'CUPOM: {str(coupon).strip()[:16]}', (234, 88, 12), (255, 255, 255)))
                if pills:
                    measured = []
                    total_pw = 0
                    for txt, bg_c, fg_c in pills:
                        pb = draw.textbbox((0, 0), txt, font=font_save)
                        pw = (pb[2] - pb[0]) + 40
                        ph = (pb[3] - pb[1]) + 24
                        measured.append((txt, bg_c, fg_c, pw, ph))
                        total_pw += pw
                    total_pw += 18 * (len(measured) - 1)
                    px_cur = (W - total_pw) // 2
                    for txt, bg_c, fg_c, pw, ph in measured:
                        draw.rounded_rectangle([px_cur, cur_y, px_cur + pw, cur_y + ph], radius=16, fill=bg_c)
                        draw.text((px_cur + 20, cur_y + 9), txt, font=font_save, fill=fg_c)
                        px_cur += pw + 18

            # Barra CTA no rodapé (Ato 3 muda para pergunta de engajamento que gera comentários!)
            cta_y = H - 230
            if sec >= cta_at:
                cta_bg = (250, 204, 21)
                cta_fg = (15, 23, 42)
                cta_main = f'PAGARIA {price_short_int}? COMENTA SIM OU NÃO 👇'
                cta_sub = f'LINK NA DESCRIÇÃO · GRUPO VIP {str(brand_name or "GARIMPO DE OFERTAS").upper()}'
            else:
                cta_bg = (16, 185, 129)
                cta_fg = (15, 23, 42)
                cta_main = 'COMENTA "QUERO" PARA RECEBER O LINK 👇'
                cta_sub = f'OFERTA VERIFICADA · {str(brand_name or "GARIMPO DE OFERTAS").upper()}'

            draw.rounded_rectangle([48, cta_y, W - 48, cta_y + 132], radius=24, fill=cta_bg)
            mb = draw.textbbox((0, 0), cta_main, font=font_cta)
            mw = mb[2] - mb[0]
            draw.text(((W - mw) // 2, cta_y + 22), cta_main, font=font_cta, fill=cta_fg)
            sb2 = draw.textbbox((0, 0), cta_sub, font=font_cta_sub)
            sw2 = sb2[2] - sb2[0]
            draw.text(((W - sw2) // 2, cta_y + 76), cta_sub, font=font_cta_sub, fill=cta_fg)

            proc.stdin.write(canvas.tobytes())

        proc.stdin.close()
        stderr_out = proc.stderr.read().decode('utf-8', errors='replace')
        ret = proc.wait(timeout=90)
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
    finally:
        if tmp_audio and tmp_audio.exists():
            try:
                tmp_audio.unlink()
            except Exception:
                pass


def _load_recent_video_history(days=14):
    """Retorna (seen_ids, seen_titles) dos vídeos gerados nos últimos N dias para nunca repetir produto."""
    seen_ids = set()
    seen_titles = set()
    videos_root = Path(settings.BASE_DIR) / 'media' / 'videos'
    if not videos_root.exists():
        return seen_ids, seen_titles
    today = timezone.localdate()
    for offset in range(1, days + 1):
        day_str = (today - timedelta(days=offset)).isoformat()
        mpath = videos_root / day_str / 'videos_manifest.json'
        if not mpath.exists():
            continue
        try:
            rows = json.loads(mpath.read_text(encoding='utf-8')) or []
        except Exception:
            continue
        for row in rows:
            oid = str(row.get('offer_id') or '').strip()
            if oid:
                seen_ids.add(oid)
            t = _clean_short_product_name(row.get('title') or row.get('caption') or '', max_len=36).lower()
            if t:
                seen_titles.add(t)
    return seen_ids, seen_titles


def _score_offer_for_short_video(offer):
    """Pontua ofertas com maior potencial de visualização e engajamento real no YouTube Shorts."""
    title = offer.get('title') or ''
    low_title = title.lower()
    if _is_vip_blocked_niche_title(title) or any(k in low_title for k in ('pokémon', 'pokemon', 'booster', 'tcg')):
        return -1000
    price = float(offer.get('price') or 0)
    disc = int(offer.get('discount_pct') or 0)
    coupon = (offer.get('coupon') or '').strip()
    known_brand = _is_known_brand_title(title)

    # Evita descontos inflados/suspeitos (>=75%) em produtos genéricos sem marca e sem cupom
    if disc >= 75 and not known_brand and not coupon:
        return -500

    score = min(disc, 65)
    if known_brand:
        score += 35
    if coupon:
        score += 25
    if 25.0 <= price <= 250.0:
        score += 25
    elif price > 600.0:
        score -= 20
    if offer.get('category') in ('home', 'technology', 'beauty'):
        score += 12
    return score


def _build_engaging_short_title(offer):
    short_name = _clean_short_product_name(offer.get('title') or '', max_len=48)
    price_val = float(offer.get('price') or 0)
    orig_val = float(offer.get('original_price') or 0)
    price_str = _format_brl(price_val)
    store = (offer.get('store_label') or '').strip()
    savings = (orig_val - price_val) if orig_val > price_val else 0

    store_phrase = _store_prep(store)
    templates = [
        f'Você pagaria {price_str} nisso? {short_name} 😱',
        f'Não compra {short_name} antes de ver esse preço! 👀',
        f'Achadinho de {price_str}{f" {store_phrase}" if store_phrase else ""}: {short_name} 🔥',
    ]
    if savings >= 20:
        templates.append(f'Baixou {_format_brl(savings)} hoje! {short_name} por {price_str} 👇')
    return random.choice(templates)


def generate_top3_engagement_video(
    offers_list,
    theme_title='3 ACHADINHOS QUE BAIXARAM HOJE',
    brand_name='GARIMPO DE OFERTAS',
    output_dir=None,
    filename_prefix='top3_short',
    fps=20,
    enable_voice=True,
):
    """
    Gera vídeo MP4 vertical 1080x1920 no formato TOP 3 de Alto Engajamento (~16-20s):
    - Cena 0 (Gancho): Colagem dos 3 produtos + "O #1 É O MELHOR 👇"
    - Cenas 1, 2, 3: Revelação rápida do #3 -> #2 -> 🏆 #1 com zoom dinâmico e preços
    - Cena 4 (CTA Comentário): 3 miniaturas numeradas + "QUAL VOCÊ LEVARIA? COMENTA 1, 2 OU 3 👇"
    - Narração neural PT-BR sincronizada (edge-tts)
    """
    ffmpeg_exe = _get_ffmpeg_executable()
    if not ffmpeg_exe or not offers_list or len(offers_list) < 3:
        return None

    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageOps
    except ImportError:
        return None

    top3 = offers_list[:3]
    loaded = []
    for off in top3:
        raw_bytes = _download_image_bytes(off.get('thumbnail') or '')
        if not raw_bytes:
            return None
        try:
            img = Image.open(io.BytesIO(raw_bytes)).convert('RGBA')
        except Exception:
            return None
        price_val = float(off.get('price') or 0)
        orig_val = float(off.get('original_price') or 0) if off.get('original_price') else None
        disc = int(off.get('discount_pct') or 0)
        if not disc and orig_val and orig_val > price_val > 0:
            disc = round(((orig_val - price_val) / orig_val) * 100)
        savings = (orig_val - price_val) if (orig_val and orig_val > price_val) else 0
        loaded.append({
            'img': img,
            'title': _clean_short_product_name(off.get('title') or '', max_len=46),
            'price': price_val,
            'orig': orig_val,
            'disc': disc,
            'savings': savings,
            'store': (off.get('store_label') or '').strip(),
            'coupon': (off.get('coupon') or '').strip(),
        })

    # Ordem de exibição: #3 -> #2 -> #1 (o melhor fica pro final para segurar retenção!)
    order = [
        (3, loaded[2]),
        (2, loaded[1]),
        (1, loaded[0]),
    ]

    # Monta roteiro animado de narração PT-BR (alinhado ao tema/categoria quando informado)
    theme_phrase = f' de {theme_title}' if (theme_title and theme_title != '3 ACHADINHOS QUE BAIXARAM HOJE') else ''
    script_parts = [
        f'Três achadinhos{theme_phrase} que baixaram muito hoje, e o número um tá absurdo!',
        f'Número três: {loaded[2]["title"]}, por apenas {_price_spoken(loaded[2]["price"])}!',
        f'Número dois: {loaded[1]["title"]}, saindo por {_price_spoken(loaded[1]["price"])}!',
        f'E em primeiro lugar: {loaded[0]["title"]}, por só {_price_spoken(loaded[0]["price"])}!',
        'Qual dos três você levaria? Comenta um, dois ou três aqui embaixo e já segue o perfil pra não perder os achados de amanhã!',
    ]
    script_text = ' '.join(script_parts)

    duration_sec = 16.5
    tmp_audio = None
    has_audio = False
    if enable_voice:
        try:
            tmp_dir = Path(tempfile.gettempdir()) / 'santana_shorts_tts'
            tmp_dir.mkdir(parents=True, exist_ok=True)
            adig = hashlib.md5(script_text.encode('utf-8')).hexdigest()[:10]
            tmp_audio = tmp_dir / f'top3_voice_{adig}.mp3'
            if _generate_voiceover_mp3(script_text, tmp_audio):
                adur = _probe_audio_duration(ffmpeg_exe, tmp_audio)
                if adur > 4.0:
                    duration_sec = max(14.0, min(26.0, adur + 0.6))
                    has_audio = True
        except Exception:
            has_audio = False

    W, H = 1080, 1920
    total_frames = int(duration_sec * fps)

    # Divide o tempo em 5 blocos proporcionais à duração real do áudio
    t_intro = duration_sec * 0.14
    t_item3 = duration_sec * 0.36
    t_item2 = duration_sec * 0.58
    t_item1 = duration_sec * 0.81

    font_big = _load_font(62, bold=True)
    font_hook = _load_font(46, bold=True)
    font_rank = _load_font(54, bold=True)
    font_title = _load_font(44, bold=True)
    font_old = _load_font(40, bold=False)
    font_now = _load_font(96, bold=True)
    font_save = _load_font(34, bold=True)
    font_mini = _load_font(30, bold=True)
    font_cta = _load_font(38, bold=True)
    font_cta_sub = _load_font(26, bold=True)

    # Pré-renderiza fundos desfocados para cada item
    item_bgs = []
    for it in loaded:
        rgb_full = Image.new('RGB', it['img'].size, (24, 28, 42))
        rgb_full.paste(it['img'], mask=it['img'].split()[3])
        bg = ImageOps.fit(rgb_full, (W, H), method=Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=58)).convert('RGBA')
        ov = Image.new('RGBA', (W, H), (10, 14, 26, 175))
        item_bgs.append(Image.alpha_composite(bg, ov).convert('RGB'))

    # Pré-renderiza miniaturas quadradas (para intro e tela final)
    def _make_thumb(pil_rgba, size=290, radius=28):
        box = Image.new('RGB', (size, size), (255, 255, 255))
        cp = pil_rgba.copy()
        cp.thumbnail((size - 24, size - 24), Image.Resampling.LANCZOS)
        box.paste(cp, ((size - cp.width) // 2, (size - cp.height) // 2), mask=cp.split()[3])
        m = Image.new('L', (size, size), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, size, size], radius=radius, fill=255)
        return box, m

    thumbs = [_make_thumb(it['img'], 290, 28) for it in loaded]

    card_size = 620
    border_w = 10
    inner_size = card_size - border_w * 2
    cx = (W - card_size) // 2
    cy = 280
    card_mask = Image.new('L', (inner_size, inner_size), 0)
    ImageDraw.Draw(card_mask).rounded_rectangle([0, 0, inner_size, inner_size], radius=34, fill=255)

    digest = hashlib.md5(f'top3|{loaded[0]["title"]}|{loaded[1]["title"]}|{loaded[2]["title"]}'.encode('utf-8')).hexdigest()[:12]
    out_base = Path(output_dir) if output_dir else Path(settings.BASE_DIR) / 'media' / 'videos'
    out_base.mkdir(parents=True, exist_ok=True)
    out_path = out_base / f'{filename_prefix}_{digest}.mp4'

    cmd = [
        ffmpeg_exe,
        '-y',
        '-loglevel', 'error',
        '-f', 'rawvideo',
        '-vcodec', 'rawvideo',
        '-s', f'{W}x{H}',
        '-pix_fmt', 'rgb24',
        '-r', str(fps),
        '-i', '-',
    ]
    if has_audio and tmp_audio and tmp_audio.exists():
        cmd += ['-i', str(tmp_audio), '-c:a', 'aac', '-b:a', '128k', '-shortest']
    else:
        cmd += ['-an']
    cmd += [
        '-vcodec', 'libx264',
        '-pix_fmt', 'yuv420p',
        '-preset', 'veryfast',
        '-crf', '22',
        '-movflags', '+faststart',
        str(out_path),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for frame_idx in range(total_frames):
            progress = frame_idx / max(1, total_frames - 1)
            sec = frame_idx / float(fps)

            if sec < t_intro:
                # CENA 0: Gancho com os 3 produtos + promessa "O #1 É O MELHOR"
                canvas = item_bgs[0].copy()
                draw = ImageDraw.Draw(canvas)
                draw.rectangle([0, 0, W, 14], fill=(30, 41, 59))
                draw.rectangle([0, 0, int(W * progress), 14], fill=(250, 204, 21))

                if theme_title and theme_title != '3 ACHADINHOS QUE BAIXARAM HOJE':
                    lines_intro = [f'TOP 3 DE {theme_title.upper()}', 'QUE BAIXARAM HOJE 🔥']
                else:
                    lines_intro = ['TOP 3 ACHADINHOS', 'QUE BAIXARAM HOJE 🔥']
                iy = 240
                for ln in lines_intro:
                    lb = draw.textbbox((0, 0), ln, font=font_big)
                    lw = lb[2] - lb[0]
                    draw.text(((W - lw) // 2 + 3, iy + 3), ln, font=font_big, fill=(0, 0, 0))
                    draw.text(((W - lw) // 2, iy), ln, font=font_big, fill=(255, 255, 255))
                    iy += 82

                sub_badge = 'ESPERA VER O #1 (TÁ ABSURDO) 👇'
                sb = draw.textbbox((0, 0), sub_badge, font=font_hook)
                sw = sb[2] - sb[0]
                draw.rounded_rectangle([(W - sw - 70) // 2, iy + 20, (W + sw + 70) // 2, iy + 102], radius=24, fill=(250, 204, 21))
                draw.text(((W - sw) // 2, iy + 36), sub_badge, font=font_hook, fill=(15, 23, 42))

                # 3 miniaturas lado a lado
                start_x = (W - (290 * 3 + 36 * 2)) // 2
                ty_box = 650
                for idx_t, (tbox, tmask) in enumerate(thumbs):
                    tx = start_x + idx_t * (290 + 36)
                    draw.rounded_rectangle([tx - 6, ty_box - 6, tx + 296, ty_box + 296], radius=32, fill=(255, 255, 255))
                    canvas.paste(tbox, (tx, ty_box), mask=tmask)
                    draw = ImageDraw.Draw(canvas)
                    lbl = f'#{idx_t + 1}'
                    draw.rounded_rectangle([tx + 12, ty_box + 12, tx + 96, ty_box + 70], radius=14, fill=(220, 38, 38) if idx_t == 0 else (15, 23, 42))
                    draw.text((tx + 28, ty_box + 20), lbl, font=font_save, fill=(255, 255, 255))

            elif sec < t_item1:
                # CENAS 1, 2, 3: #3 -> #2 -> #1
                if sec < t_item3:
                    rank_num, it, bg_idx = 3, loaded[2], 2
                    local_p = (sec - t_intro) / max(0.1, t_item3 - t_intro)
                elif sec < t_item2:
                    rank_num, it, bg_idx = 2, loaded[1], 1
                    local_p = (sec - t_item3) / max(0.1, t_item2 - t_item3)
                else:
                    rank_num, it, bg_idx = 1, loaded[0], 0
                    local_p = (sec - t_item2) / max(0.1, t_item1 - t_item2)

                canvas = item_bgs[bg_idx].copy()
                draw = ImageDraw.Draw(canvas)
                draw.rectangle([0, 0, W, 14], fill=(30, 41, 59))
                draw.rectangle([0, 0, int(W * progress), 14], fill=(250, 204, 21))

                # Selo do Ranking no topo
                rank_label = '🏆 #1 MELHOR ACHADO DE HOJE' if rank_num == 1 else f'🔥 ACHADINHO #{rank_num}'
                rank_bg = (250, 204, 21) if rank_num == 1 else (16, 185, 129)
                rb = draw.textbbox((0, 0), rank_label, font=font_rank if rank_num != 1 else font_hook)
                rw = rb[2] - rb[0]
                rf = font_rank if rank_num != 1 else font_hook
                draw.rounded_rectangle([(W - rw - 80) // 2, 92, (W + rw + 80) // 2, 182], radius=26, fill=rank_bg)
                draw.text(((W - rw) // 2, 112), rank_label, font=rf, fill=(15, 23, 42))

                # Card do produto com zoom dinâmico
                draw.rounded_rectangle([cx, cy, cx + card_size, cy + card_size], radius=44, fill=(255, 255, 255))
                inner_box = Image.new('RGB', (inner_size, inner_size), (255, 255, 255))
                scale = 1.0 + 0.14 * min(1.0, local_p)
                zdim = int((inner_size - 24) * scale)
                icp = it['img'].copy()
                icp.thumbnail((zdim, zdim), Image.Resampling.BILINEAR)
                inner_box.paste(icp, ((inner_size - icp.width) // 2, (inner_size - icp.height) // 2), mask=icp.split()[3])
                canvas.paste(inner_box, (cx + border_w, cy + border_w), mask=card_mask)
                draw = ImageDraw.Draw(canvas)

                if it['disc'] > 0:
                    btxt = f'-{it["disc"]}% OFF'
                    bb = draw.textbbox((0, 0), btxt, font=font_save)
                    draw.rounded_rectangle([cx + 22, cy + 22, cx + 22 + (bb[2] - bb[0]) + 40, cy + 22 + (bb[3] - bb[1]) + 24], radius=16, fill=(220, 38, 38))
                    draw.text((cx + 42, cy + 32), btxt, font=font_save, fill=(255, 255, 255))

                # Título
                ty = cy + card_size + 42
                for ln in textwrap.wrap(it['title'], width=30)[:2]:
                    lb = draw.textbbox((0, 0), ln, font=font_title)
                    draw.text(((W - (lb[2] - lb[0])) // 2, ty), ln, font=font_title, fill=(248, 250, 252))
                    ty += 56

                # Preço
                py = ty + 28
                if it['orig'] and it['orig'] > it['price']:
                    ot = f'de {_format_brl(it["orig"])}'
                    ob = draw.textbbox((0, 0), ot, font=font_old)
                    ox = (W - (ob[2] - ob[0])) // 2
                    draw.text((ox, py), ot, font=font_old, fill=(203, 213, 225))
                    oabs = draw.textbbox((ox, py), ot, font=font_old)
                    my = (oabs[1] + oabs[3]) // 2 + 2
                    draw.line([(oabs[0] - 6, my), (oabs[2] + 6, my)], fill=(248, 113, 113), width=5)
                    py += 54

                nt = f'por {_format_brl(it["price"])}'
                nb = draw.textbbox((0, 0), nt, font=font_now)
                nx = (W - (nb[2] - nb[0])) // 2
                draw.text((nx + 3, py + 4), nt, font=font_now, fill=(0, 0, 0))
                draw.text((nx, py), nt, font=font_now, fill=(52, 211, 153))
                py += (nb[3] - nb[1]) + 32

                if it['savings'] >= 5:
                    stxt = f'Economize {_format_brl(it["savings"])}'
                    sb = draw.textbbox((0, 0), stxt, font=font_save)
                    sw = (sb[2] - sb[0]) + 44
                    draw.rounded_rectangle([(W - sw) // 2, py, (W + sw) // 2, py + 58], radius=16, fill=(6, 95, 70))
                    draw.text(((W - (sb[2] - sb[0])) // 2, py + 11), stxt, font=font_save, fill=(209, 250, 229))

            else:
                # CENA 4 (FINAL): 3 miniaturas numeradas + CTA interativo "COMENTA 1, 2 OU 3 👇"
                canvas = item_bgs[0].copy()
                draw = ImageDraw.Draw(canvas)
                draw.rectangle([0, 0, W, 14], fill=(30, 41, 59))
                draw.rectangle([0, 0, int(W * progress), 14], fill=(250, 204, 21))

                q1 = 'QUAL VOCÊ LEVARIA?'
                qb = draw.textbbox((0, 0), q1, font=font_big)
                draw.text(((W - (qb[2] - qb[0])) // 2, 210), q1, font=font_big, fill=(255, 255, 255))

                start_x = (W - (290 * 3 + 36 * 2)) // 2
                ty_box = 420
                for idx_t, (tbox, tmask) in enumerate(thumbs):
                    tx = start_x + idx_t * (290 + 36)
                    draw.rounded_rectangle([tx - 6, ty_box - 6, tx + 296, ty_box + 296], radius=32, fill=(250, 204, 21) if idx_t == 0 else (255, 255, 255))
                    canvas.paste(tbox, (tx, ty_box), mask=tmask)
                    draw = ImageDraw.Draw(canvas)
                    lbl = f'#{idx_t + 1}'
                    draw.rounded_rectangle([tx + 12, ty_box + 12, tx + 96, ty_box + 70], radius=14, fill=(220, 38, 38) if idx_t == 0 else (15, 23, 42))
                    draw.text((tx + 28, ty_box + 20), lbl, font=font_save, fill=(255, 255, 255))
                    pr_txt = _format_brl(loaded[idx_t]['price'])
                    pb = draw.textbbox((0, 0), pr_txt, font=font_mini)
                    draw.text((tx + (290 - (pb[2] - pb[0])) // 2, ty_box + 314), pr_txt, font=font_mini, fill=(52, 211, 153))

                # Caixa CTA amarela vibrante
                cta_y = 920
                draw.rounded_rectangle([54, cta_y, W - 54, cta_y + 170], radius=28, fill=(250, 204, 21))
                cmain = 'COMENTA 1, 2 OU 3 AQUI EMBAIXO 👇'
                cb = draw.textbbox((0, 0), cmain, font=font_cta)
                draw.text(((W - (cb[2] - cb[0])) // 2, cta_y + 34), cmain, font=font_cta, fill=(15, 23, 42))
                csub = f'TODOS OS LINKS NO GRUPO VIP (DESCRIÇÃO) · {str(brand_name or "GARIMPO DE OFERTAS").upper()}'
                sb2 = draw.textbbox((0, 0), csub, font=font_cta_sub)
                draw.text(((W - (sb2[2] - sb2[0])) // 2, cta_y + 104), csub, font=font_cta_sub, fill=(15, 23, 42))

            proc.stdin.write(canvas.tobytes())

        proc.stdin.close()
        stderr_out = proc.stderr.read().decode('utf-8', errors='replace')
        ret = proc.wait(timeout=120)
        if ret != 0 or not out_path.exists():
            logger.warning('FFmpeg TOP 3 retornou erro %s: %s', ret, stderr_out[-400:])
            return None
        return str(out_path)
    except Exception:
        logger.warning('Falha ao gerar vídeo TOP 3 de engajamento.', exc_info=True)
        try:
            proc.kill()
        except Exception:
            pass
        return None
    finally:
        if tmp_audio and tmp_audio.exists():
            try:
                tmp_audio.unlink()
            except Exception:
                pass


PEXELS_GAMEPLAY_QUERIES = [
    'gaming',
    'neon arcade',
    'video game',
    'car racing',
    'cyberpunk neon',
    'gaming setup',
]


def sync_pexels_gameplay_clips(max_clips=6, min_existing=4):
    """
    Baixa automaticamente clipes MP4 HD livres de direitos autorais via API oficial do Pexels
    para backend/media/gameplay_clips/ quando PEXELS_API_KEY estiver configurada no .env.
    """
    import os
    import urllib.parse
    import urllib.request

    api_key = (os.getenv('PEXELS_API_KEY') or getattr(settings, 'PEXELS_API_KEY', '') or '').strip()
    if not api_key:
        return {'ok': False, 'downloaded': 0, 'reason': 'PEXELS_API_KEY não configurada.'}

    existing = list_gameplay_clips()
    if len(existing) >= min_existing:
        return {'ok': True, 'downloaded': 0, 'existing': len(existing), 'reason': 'already_populated'}

    clips_dir = get_gameplay_clips_dir()
    needed = max(1, max_clips - len(existing))
    downloaded = []
    queries = list(PEXELS_GAMEPLAY_QUERIES)
    random.shuffle(queries)

    for query in queries:
        if len(downloaded) >= needed:
            break
        url = (
            'https://api.pexels.com/videos/search?'
            + urllib.parse.urlencode({'query': query, 'per_page': 5, 'size': 'medium'})
        )
        req = urllib.request.Request(
            url,
            headers={'Authorization': api_key, 'User-Agent': 'SantanaAfiliadosBot/1.0'},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode('utf-8', errors='replace'))
        except Exception as exc:
            logger.warning('Falha ao consultar Pexels API (%s): %s', query, exc)
            continue

        for vid in data.get('videos') or []:
            if len(downloaded) >= needed:
                break
            vid_id = vid.get('id')
            duration = int(vid.get('duration') or 0)
            if not vid_id or duration < 5:
                continue
            target_file = clips_dir / f'pexels_{vid_id}.mp4'
            if target_file.exists() and target_file.stat().st_size > 10_000:
                continue

            # Escolhe arquivo MP4 HD razoável (entre 720px e 1920px, evitando 4K gigante)
            vfiles = [
                f for f in (vid.get('video_files') or [])
                if (f.get('file_type') or '').lower() == 'video/mp4' and f.get('link')
            ]
            if not vfiles:
                continue
            vfiles.sort(key=lambda f: abs(int(f.get('width') or 1280) - 1280))
            best = vfiles[0]
            try:
                dl_req = urllib.request.Request(
                    best['link'],
                    headers={'User-Agent': 'SantanaAfiliadosBot/1.0'},
                )
                with urllib.request.urlopen(dl_req, timeout=45) as dl_resp:
                    raw = dl_resp.read()
                if len(raw) > 50_000:
                    target_file.write_bytes(raw)
                    downloaded.append(str(target_file))
            except Exception as dl_exc:
                logger.warning('Falha ao baixar clipe Pexels #%s: %s', vid_id, dl_exc)

    return {'ok': True, 'downloaded': len(downloaded), 'files': downloaded}


ARCHIVE_NO_COPYRIGHT_GAMEPLAY_URLS = [
    'https://archive.org/download/minecraft-parkour-gameplay-no-copyright-4-k/Minecraft%20Parkour%20Gameplay%20No%20Copyright%20%284K%29.mp4',
    'https://archive.org/download/minecraft-parkour-gameplay-no-copyright-480p/Minecraft%20Parkour%20Gameplay%20No%20Copyright_480p.mp4',
]


def sync_archive_gameplay_clips(max_clips=4, clip_duration=25, min_existing=3):
    """
    Baixa automaticamente trechos curtos (25s, HD, sem áudio) de gameplays No Copyright
    (Minecraft Parkour) direto do Internet Archive via FFmpeg — sem precisar de login nem API key!
    """
    ffmpeg_exe = _get_ffmpeg_executable()
    if not ffmpeg_exe:
        return {'ok': False, 'downloaded': 0, 'reason': 'ffmpeg_missing'}

    existing = list_gameplay_clips()
    if len(existing) >= min_existing:
        return {'ok': True, 'downloaded': 0, 'existing': len(existing), 'reason': 'already_populated'}

    clips_dir = get_gameplay_clips_dir()
    needed = max(1, max_clips - len(existing))
    downloaded = []
    # Pontos iniciais variados (em segundos) para cada trecho ser diferente
    start_offsets = [15, 75, 145, 220, 310, 420]
    random.shuffle(start_offsets)

    for idx in range(needed):
        src_url = ARCHIVE_NO_COPYRIGHT_GAMEPLAY_URLS[idx % len(ARCHIVE_NO_COPYRIGHT_GAMEPLAY_URLS)]
        ss = start_offsets[idx % len(start_offsets)]
        out_file = clips_dir / f'minecraft_parkour_clip_{idx + 1:02d}_{ss}s.mp4'
        if out_file.exists() and out_file.stat().st_size > 50_000:
            downloaded.append(str(out_file))
            continue
        cmd = [
            ffmpeg_exe,
            '-y',
            '-loglevel', 'error',
            '-ss', str(ss),
            '-i', src_url,
            '-t', str(clip_duration),
            '-an',
            '-vf', 'scale=1080:-2',
            '-c:v', 'libx264',
            '-pix_fmt', 'yuv420p',
            '-preset', 'veryfast',
            '-crf', '23',
            '-movflags', '+faststart',
            str(out_file),
        ]
        try:
            proc = subprocess.run(cmd, timeout=90, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if proc.returncode == 0 and out_file.exists() and out_file.stat().st_size > 50_000:
                downloaded.append(str(out_file))
            else:
                out_file.unlink(missing_ok=True)
        except Exception as exc:
            logger.warning('Falha ao baixar trecho Minecraft Parkour (%ss): %s', ss, exc)
            out_file.unlink(missing_ok=True)

    return {'ok': len(downloaded) > 0, 'downloaded': len(downloaded), 'files': downloaded}


def sync_pixabay_gameplay_clips(max_clips=6, min_existing=4):
    """
    Baixa automaticamente clipes MP4 HD livres de direitos autorais via API oficial do Pixabay
    para backend/media/gameplay_clips/ quando PIXABAY_API_KEY estiver configurada no .env.
    """
    import os
    import urllib.parse
    import urllib.request

    api_key = (os.getenv('PIXABAY_API_KEY') or getattr(settings, 'PIXABAY_API_KEY', '') or '').strip()
    if not api_key:
        return {'ok': False, 'downloaded': 0, 'reason': 'PIXABAY_API_KEY não configurada.'}

    existing = list_gameplay_clips()
    if len(existing) >= min_existing:
        return {'ok': True, 'downloaded': 0, 'existing': len(existing), 'reason': 'already_populated'}

    clips_dir = get_gameplay_clips_dir()
    needed = max(1, max_clips - len(existing))
    downloaded = []
    queries = list(PEXELS_GAMEPLAY_QUERIES)
    random.shuffle(queries)

    for query in queries:
        if len(downloaded) >= needed:
            break
        url = (
            'https://pixabay.com/api/videos/?'
            + urllib.parse.urlencode({'key': api_key, 'q': query, 'per_page': 5, 'safesearch': 'true'})
        )
        req = urllib.request.Request(url, headers={'User-Agent': 'SantanaAfiliadosBot/1.0'})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode('utf-8', errors='replace'))
        except Exception as exc:
            logger.warning('Falha ao consultar Pixabay API (%s): %s', query, exc)
            continue

        for hit in data.get('hits') or []:
            if len(downloaded) >= needed:
                break
            vid_id = hit.get('id')
            duration = int(hit.get('duration') or 0)
            if not vid_id or duration < 5:
                continue
            target_file = clips_dir / f'pixabay_{vid_id}.mp4'
            if target_file.exists() and target_file.stat().st_size > 10_000:
                continue

            videos = hit.get('videos') or {}
            chosen = videos.get('medium') or videos.get('small') or videos.get('large') or {}
            dl_url = (chosen.get('url') or '').strip()
            if not dl_url:
                continue
            try:
                dl_req = urllib.request.Request(dl_url, headers={'User-Agent': 'SantanaAfiliadosBot/1.0'})
                with urllib.request.urlopen(dl_req, timeout=45) as dl_resp:
                    raw = dl_resp.read()
                if len(raw) > 50_000:
                    target_file.write_bytes(raw)
                    downloaded.append(str(target_file))
            except Exception as dl_exc:
                logger.warning('Falha ao baixar clipe Pixabay #%s: %s', vid_id, dl_exc)

    return {'ok': True, 'downloaded': len(downloaded), 'files': downloaded}


def get_gameplay_clips_dir():
    d = Path(settings.BASE_DIR) / 'media' / 'gameplay_clips'
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_gameplay_clips():
    clips_dir = get_gameplay_clips_dir()
    exts = {'.mp4', '.mov', '.webm', '.mkv'}
    return sorted(
        p for p in clips_dir.iterdir()
        if p.is_file() and p.suffix.lower() in exts and p.stat().st_size > 10_000
    )


def generate_gameplay_split_short_video(
    title,
    price,
    original_price=None,
    discount_pct=0,
    store_label='',
    thumbnail_url='',
    coupon='',
    brand_name='GARIMPO DE OFERTAS',
    gameplay_clip_path=None,
    output_dir=None,
    filename_prefix='split_short',
    duration_sec=10.0,
    fps=20,
    enable_voice=True,
):
    """
    Gera vídeo MP4 vertical 1080x1920 em TELA DIVIDIDA (Split-Screen Viral):
    - Metade superior (1080x960): Card animado da oferta em 3 atos (gancho -> revelação do preço -> CTA)
    - Metade inferior (1080x960): Trecho aleatório de gameplay em movimento (sem áudio original p/ evitar copyright)
    - Áudio: Narração neural PT-BR (edge-tts) sincronizada com a duração do vídeo
    """
    ffmpeg_exe = _get_ffmpeg_executable()
    if not ffmpeg_exe:
        return None

    clip_path = Path(gameplay_clip_path) if gameplay_clip_path else None
    if not clip_path or not clip_path.exists():
        clips = list_gameplay_clips()
        if not clips:
            return None
        clip_path = random.choice(clips)

    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageOps
    except ImportError:
        return None

    try:
        raw_bytes = _download_image_bytes(thumbnail_url)
        if not raw_bytes:
            return None
        prod_src = Image.open(io.BytesIO(raw_bytes)).convert('RGBA')
    except Exception:
        return None

    W, HALF_H = 1080, 960
    price_val = float(price)
    orig_val = float(original_price) if original_price else None
    calc_discount = int(discount_pct or 0)
    if not calc_discount and orig_val and orig_val > price_val > 0:
        calc_discount = round(((orig_val - price_val) / orig_val) * 100)
    savings = (orig_val - price_val) if (orig_val and orig_val > price_val) else 0

    clean_title = ' '.join(str(title or '').split())
    short_display = _clean_short_product_name(clean_title, max_len=64)
    wrapped = textwrap.wrap(short_display, width=32)[:2]

    # Narração PT-BR sincronizada
    tmp_audio = None
    has_audio = False
    if enable_voice:
        try:
            tmp_dir = Path(tempfile.gettempdir()) / 'santana_shorts_tts'
            tmp_dir.mkdir(parents=True, exist_ok=True)
            adig = hashlib.md5(f'split_tts|{clean_title}|{price_val}'.encode('utf-8')).hexdigest()[:10]
            tmp_audio = tmp_dir / f'split_voice_{adig}.mp3'
            script = _build_voiceover_script(
                title=clean_title,
                price=price_val,
                original_price=orig_val,
                store_label=store_label,
                coupon=coupon,
            )
            if _generate_voiceover_mp3(script, tmp_audio):
                adur = _probe_audio_duration(ffmpeg_exe, tmp_audio)
                if adur > 2.0:
                    duration_sec = max(8.5, min(16.0, adur + 0.55))
                    has_audio = True
        except Exception:
            has_audio = False

    total_frames = int(duration_sec * fps)
    reveal_at = 2.4
    cta_at = max(reveal_at + 2.5, duration_sec - 3.0)

    # Escolhe ponto inicial aleatório no clipe de gameplay para variar sempre
    clip_dur = _probe_audio_duration(ffmpeg_exe, clip_path)
    if clip_dur > duration_sec + 2.0:
        clip_start = round(random.uniform(0.5, max(0.6, clip_dur - duration_sec - 1.0)), 2)
    else:
        clip_start = 0.0

    hook_text = random.choice(VIRAL_HOOKS)
    font_hook = _load_font(40, bold=True)
    font_badge = _load_font(34, bold=True)
    font_store = _load_font(26, bold=True)
    font_title = _load_font(36, bold=True)
    font_tease = _load_font(36, bold=True)
    font_old = _load_font(34, bold=False)
    font_now = _load_font(78, bold=True)
    font_save = _load_font(28, bold=True)
    font_cta = _load_font(32, bold=True)

    # Fundo desfocado para a metade superior (1080x960)
    prod_rgb_full = Image.new('RGB', prod_src.size, (26, 30, 44))
    prod_rgb_full.paste(prod_src, mask=prod_src.split()[3])
    bg_blur = ImageOps.fit(prod_rgb_full, (W, HALF_H), method=Image.Resampling.LANCZOS)
    bg_blur = bg_blur.filter(ImageFilter.GaussianBlur(radius=48)).convert('RGBA')
    bg_overlay = Image.new('RGBA', (W, HALF_H), (12, 16, 28, 175))
    top_base_bg = Image.alpha_composite(bg_blur, bg_overlay).convert('RGB')

    # Card do produto compacto na metade superior (à esquerda, informações à direita)
    card_size = 430
    border_w = 8
    inner_size = card_size - border_w * 2
    cx, cy = 44, 165
    card_mask = Image.new('L', (inner_size, inner_size), 0)
    ImageDraw.Draw(card_mask).rounded_rectangle([0, 0, inner_size, inner_size], radius=26, fill=255)

    digest = hashlib.md5(f'split|{clean_title}|{price_val}|{clip_path.name}'.encode('utf-8')).hexdigest()[:12]
    out_base = Path(output_dir) if output_dir else Path(settings.BASE_DIR) / 'media' / 'videos'
    out_base.mkdir(parents=True, exist_ok=True)
    out_path = out_base / f'{filename_prefix}_{digest}.mp4'

    # Renderiza metade superior via pipe (input 0) + gameplay (input 1) + áudio PT-BR (input 2)
    # filter_complex faz crop/scale do gameplay para 1080x960 e empilha com vstack!
    cmd = [
        ffmpeg_exe,
        '-y',
        '-loglevel', 'error',
        '-f', 'rawvideo',
        '-vcodec', 'rawvideo',
        '-s', f'{W}x{HALF_H}',
        '-pix_fmt', 'rgb24',
        '-r', str(fps),
        '-i', '-',
        '-stream_loop', '-1',
        '-ss', str(clip_start),
        '-i', str(clip_path),
    ]
    if has_audio and tmp_audio and tmp_audio.exists():
        cmd += ['-i', str(tmp_audio)]

    filter_complex = (
        f'[1:v]scale={W}:{HALF_H}:force_original_aspect_ratio=increase,'
        f'crop={W}:{HALF_H},fps={fps},format=yuv420p[bot];'
        f'[0:v]format=yuv420p[top];'
        f'[top][bot]vstack=inputs=2[vout]'
    )
    cmd += [
        '-filter_complex', filter_complex,
        '-map', '[vout]',
    ]
    if has_audio and tmp_audio and tmp_audio.exists():
        cmd += ['-map', '2:a:0', '-c:a', 'aac', '-b:a', '128k']
    else:
        cmd += ['-an']

    cmd += [
        '-t', f'{duration_sec:.2f}',
        '-c:v', 'libx264',
        '-pix_fmt', 'yuv420p',
        '-preset', 'veryfast',
        '-crf', '22',
        '-movflags', '+faststart',
        str(out_path),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        price_short_int = f'R$ {int(round(price_val))}'
        right_x = cx + card_size + 34
        for frame_idx in range(total_frames):
            progress = frame_idx / max(1, total_frames - 1)
            sec = frame_idx / float(fps)

            canvas = top_base_bg.copy()
            draw = ImageDraw.Draw(canvas)

            # Barra de progresso animada no topo
            draw.rectangle([0, 0, W, 12], fill=(30, 41, 59))
            draw.rectangle([0, 0, int(W * progress), 12], fill=(250, 204, 21))

            # Gancho superior
            hb = draw.textbbox((0, 0), hook_text, font=font_hook)
            hw = hb[2] - hb[0]
            hh = hb[3] - hb[1]
            pw = min(W - 60, hw + 64)
            px = (W - pw) // 2
            draw.rounded_rectangle([px, 38, px + pw, 38 + hh + 34], radius=20, fill=(250, 204, 21))
            draw.text(((W - hw) // 2, 52), hook_text, font=font_hook, fill=(15, 23, 42))

            # Card do produto (esquerda) com zoom dinâmico
            draw.rounded_rectangle([cx, cy, cx + card_size, cy + card_size], radius=34, fill=(255, 255, 255))
            inner_box = Image.new('RGB', (inner_size, inner_size), (255, 255, 255))
            scale = 1.0 + (0.14 * progress)
            zdim = int((inner_size - 20) * scale)
            icp = prod_src.copy()
            icp.thumbnail((zdim, zdim), Image.Resampling.BILINEAR)
            inner_box.paste(icp, ((inner_size - icp.width) // 2, (inner_size - icp.height) // 2), mask=icp.split()[3])
            canvas.paste(inner_box, (cx + border_w, cy + border_w), mask=card_mask)
            draw = ImageDraw.Draw(canvas)

            if calc_discount > 0 and sec >= reveal_at:
                btxt = f'-{calc_discount}% OFF'
                bb = draw.textbbox((0, 0), btxt, font=font_badge)
                draw.rounded_rectangle([cx + 14, cy + 14, cx + 14 + (bb[2] - bb[0]) + 32, cy + 14 + (bb[3] - bb[1]) + 18], radius=14, fill=(220, 38, 38))
                draw.text((cx + 30, cy + 22), btxt, font=font_badge, fill=(255, 255, 255))

            # Coluna direita: Loja + Título + Preço (com revelação após 2.4s)
            ry = cy + 6
            if store_label:
                st = str(store_label).strip().upper()
                sb = draw.textbbox((0, 0), st, font=font_store)
                draw.rounded_rectangle([right_x, ry, right_x + (sb[2] - sb[0]) + 28, ry + (sb[3] - sb[1]) + 16], radius=12, fill=(30, 41, 59))
                draw.text((right_x + 14, ry + 7), st, font=font_store, fill=(226, 232, 240))
                ry += 56

            for ln in textwrap.wrap(short_display, width=22)[:3]:
                draw.text((right_x, ry), ln, font=font_title, fill=(248, 250, 252))
                ry += 44

            ry += 18
            if sec < reveal_at:
                cnt = max(1, int(reveal_at - sec) + 1)
                t_txt = f'PREÇO EM {cnt}...'
                tb = draw.textbbox((0, 0), t_txt, font=font_tease)
                draw.rounded_rectangle([right_x, ry, right_x + (tb[2] - tb[0]) + 44, ry + (tb[3] - tb[1]) + 32], radius=18, fill=(30, 41, 59), outline=(250, 204, 21), width=3)
                draw.text((right_x + 22, ry + 14), t_txt, font=font_tease, fill=(250, 204, 21))
            else:
                if orig_val and orig_val > price_val:
                    ot = f'de {_format_brl(orig_val)}'
                    draw.text((right_x, ry), ot, font=font_old, fill=(203, 213, 225))
                    oabs = draw.textbbox((right_x, ry), ot, font=font_old)
                    my = (oabs[1] + oabs[3]) // 2 + 2
                    draw.line([(oabs[0] - 4, my), (oabs[2] + 4, my)], fill=(248, 113, 113), width=4)
                    ry += 44
                draw.text((right_x, ry), _format_brl(price_val), font=font_now, fill=(52, 211, 153))
                ry += 92
                if savings >= 5:
                    stxt = f'Economize {_format_brl(savings)}'
                    sb = draw.textbbox((0, 0), stxt, font=font_save)
                    draw.rounded_rectangle([right_x, ry, right_x + (sb[2] - sb[0]) + 28, ry + (sb[3] - sb[1]) + 18], radius=12, fill=(6, 95, 70))
                    draw.text((right_x + 14, ry + 8), stxt, font=font_save, fill=(209, 250, 229))

            # Barra CTA na base da metade superior (divisória elegante para o gameplay abaixo)
            cta_y = HALF_H - 122
            if sec >= cta_at:
                cta_bg = (250, 204, 21)
                cta_txt = f'PAGARIA {price_short_int}? COMENTA SIM OU NÃO 👇'
            else:
                cta_bg = (16, 185, 129)
                cta_txt = f'COMENTA "QUERO" · LINK NA DESCRIÇÃO ({str(brand_name or "GARIMPO").upper()})'
            draw.rounded_rectangle([36, cta_y, W - 36, cta_y + 84], radius=20, fill=cta_bg)
            cb = draw.textbbox((0, 0), cta_txt, font=font_cta)
            draw.text(((W - (cb[2] - cb[0])) // 2, cta_y + 22), cta_txt, font=font_cta, fill=(15, 23, 42))

            # Linha divisória neon entre a oferta (topo) e o gameplay (baixo)
            draw.rectangle([0, HALF_H - 8, W, HALF_H], fill=(250, 204, 21))

            proc.stdin.write(canvas.tobytes())

        proc.stdin.close()
        stderr_out = proc.stderr.read().decode('utf-8', errors='replace')
        ret = proc.wait(timeout=120)
        if ret != 0 or not out_path.exists():
            logger.warning('FFmpeg Split-Screen retornou erro %s: %s', ret, stderr_out[-400:])
            return None
        return str(out_path)
    except Exception:
        logger.warning('Falha ao gerar vídeo Split-Screen com gameplay.', exc_info=True)
        try:
            proc.kill()
        except Exception:
            pass
        return None
    finally:
        if tmp_audio and tmp_audio.exists():
            try:
                tmp_audio.unlink()
            except Exception:
                pass


CLEAN_GAMEPLAY_PROMPTS = [
    (
        'Você conseguiria passar esse parkour sem cair? 😱',
        'Você conseguiria passar esse parkour no Minecraft sem cair nenhuma vez? Comenta SIM ou NÃO aqui embaixo!',
        'COMENTA SIM OU NÃO 👇',
    ),
    (
        'Qual foi o melhor jogo da sua infância? 🎮',
        'Pergunta sincera: qual foi o melhor jogo da sua infância que você jogaria de novo hoje? Comenta aqui embaixo!',
        'COMENTA O NOME DO JOGO 👇',
    ),
    (
        'Se pudesse jogar só UM jogo pra sempre, qual seria? 🔥',
        'Se você só pudesse escolher um único jogo para jogar pelo resto da vida, qual você escolheria? Comenta aí!',
        'COMENTA SUA ESCOLHA 👇',
    ),
    (
        'PlayStation, Xbox ou PC? Quero ver nos comentários! ⚡',
        'PlayStation, Xbox, Nintendo ou PC? Qual é o melhor de todos os tempos na sua opinião? Comenta aqui embaixo!',
        'QUAL É O MELHOR? COMENTA 👇',
    ),
    (
        'Quem nunca virou a noite jogando Minecraft? 😂',
        'Seja sincero: quem nunca ficou até três da manhã jogando Minecraft ou algum jogo viciante? Comenta EU aqui embaixo!',
        'COMENTA "EU" 👇',
    ),
    (
        'Modo história sozinho ou online com amigos? 👇',
        'O que você prefere: jogar modo história sozinho em paz, ou jogar online dando risada com os amigos? Comenta um ou dois!',
        'COMENTA 1 (HISTÓRIA) OU 2 (ONLINE) 👇',
    ),
    (
        'Qual é o jogo mais difícil que você já jogou? 💀',
        'Qual foi o jogo mais difícil que já te fez passar raiva tentando zerar? Deixa nos comentários para ver se a galera conhece!',
        'COMENTA O JOGO 👇',
    ),
    (
        'Nota de 0 a 10 para esse parkour no Minecraft! 🏆',
        'Olha a precisão desses pulos no Minecraft! De zero a dez, qual nota você dá para esse parkour? Comenta sua nota!',
        'DEIXA SUA NOTA (0 A 10) 👇',
    ),
]


def generate_clean_gameplay_short_video(
    gameplay_clip_path=None,
    output_dir=None,
    filename_prefix='clean_gameplay',
    enable_voice=True,
):
    """
    Gera vídeo MP4 vertical 1080x1920 em TELA CHEIA LIMPA (100% gameplay em movimento)
    com pergunta/desafio viral narrado em PT-BR (edge-tts) e legenda limpa centralizada,
    sem cara de anúncio — ideal para furar a bolha e trazer novos inscritos no Shorts/Reels/TikTok.
    """
    ffmpeg_exe = _get_ffmpeg_executable()
    if not ffmpeg_exe:
        return None

    clip_path = Path(gameplay_clip_path) if gameplay_clip_path else None
    if not clip_path or not clip_path.exists():
        clips = list_gameplay_clips()
        if not clips:
            sync_archive_gameplay_clips(max_clips=4, clip_duration=25, min_existing=2)
            clips = list_gameplay_clips()
        if not clips:
            return None
        clip_path = random.choice(clips)

    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None

    hook_title, spoken_script, cta_pill = random.choice(CLEAN_GAMEPLAY_PROMPTS)

    duration_sec = 10.0
    tmp_audio = None
    has_audio = False
    if enable_voice:
        try:
            tmp_dir = Path(tempfile.gettempdir()) / 'santana_shorts_tts'
            tmp_dir.mkdir(parents=True, exist_ok=True)
            adig = hashlib.md5(f'clean_gp|{spoken_script}'.encode('utf-8')).hexdigest()[:10]
            tmp_audio = tmp_dir / f'clean_gp_{adig}.mp3'
            if _generate_voiceover_mp3(spoken_script, tmp_audio):
                adur = _probe_audio_duration(ffmpeg_exe, tmp_audio)
                if adur > 2.0:
                    duration_sec = max(8.5, min(16.0, adur + 0.8))
                    has_audio = True
        except Exception:
            has_audio = False

    clip_dur = _probe_audio_duration(ffmpeg_exe, clip_path)
    if clip_dur > duration_sec + 1.5:
        clip_start = round(random.uniform(0.3, max(0.5, clip_dur - duration_sec - 0.8)), 2)
    else:
        clip_start = 0.0

    # Renderiza overlay RGBA transparente (legenda limpa no topo + pílula de comentário na base)
    W, H = 1080, 1920
    overlay_img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay_img)
    font_main = _load_font(54, bold=True)
    font_cta = _load_font(38, bold=True)

    # Caixa translúcida limpa no terço superior com a pergunta viral
    wrapped = textwrap.wrap(hook_title, width=22)[:3]
    line_heights = []
    max_lw = 0
    for ln in wrapped:
        bb = draw.textbbox((0, 0), ln, font=font_main)
        max_lw = max(max_lw, bb[2] - bb[0])
        line_heights.append(bb[3] - bb[1])
    box_w = min(W - 88, max_lw + 84)
    box_h = len(wrapped) * 68 + 46
    bx = (W - box_w) // 2
    by = 230
    draw.rounded_rectangle(
        [bx, by, bx + box_w, by + box_h],
        radius=30,
        fill=(15, 23, 42, 205),
        outline=(250, 204, 21, 240),
        width=4,
    )
    ty = by + 26
    for ln in wrapped:
        lb = draw.textbbox((0, 0), ln, font=font_main)
        lw = lb[2] - lb[0]
        draw.text(((W - lw) // 2 + 2, ty + 2), ln, font=font_main, fill=(0, 0, 0, 180))
        draw.text(((W - lw) // 2, ty), ln, font=font_main, fill=(255, 255, 255, 255))
        ty += 68

    # Pílula de engajamento limpa na parte inferior (acima da área dos botões do Shorts)
    cb = draw.textbbox((0, 0), cta_pill, font=font_cta)
    cw = min(W - 96, (cb[2] - cb[0]) + 76)
    ch = (cb[3] - cb[1]) + 42
    cx_p = (W - cw) // 2
    cy_p = H - 360
    draw.rounded_rectangle([cx_p, cy_p, cx_p + cw, cy_p + ch], radius=26, fill=(250, 204, 21, 240))
    draw.text(((W - (cb[2] - cb[0])) // 2, cy_p + 18), cta_pill, font=font_cta, fill=(15, 23, 42, 255))

    tmp_overlay = Path(tempfile.gettempdir()) / f'clean_gp_overlay_{hashlib.md5(hook_title.encode("utf-8")).hexdigest()[:8]}.png'
    overlay_img.save(str(tmp_overlay), format='PNG')

    digest = hashlib.md5(f'clean_gp|{hook_title}|{clip_path.name}|{clip_start}'.encode('utf-8')).hexdigest()[:12]
    out_base = Path(output_dir) if output_dir else Path(settings.BASE_DIR) / 'media' / 'videos'
    out_base.mkdir(parents=True, exist_ok=True)
    out_path = out_base / f'{filename_prefix}_{digest}.mp4'

    cmd = [
        ffmpeg_exe,
        '-y',
        '-loglevel', 'error',
        '-stream_loop', '-1',
        '-ss', str(clip_start),
        '-i', str(clip_path),
        '-i', str(tmp_overlay),
    ]
    if has_audio and tmp_audio and tmp_audio.exists():
        cmd += ['-i', str(tmp_audio)]

    filter_complex = (
        f'[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,'
        f'crop={W}:{H},fps=30,format=yuv420p[bg];'
        f'[bg][1:v]overlay=0:0:format=auto[vout]'
    )
    cmd += [
        '-filter_complex', filter_complex,
        '-map', '[vout]',
    ]
    if has_audio and tmp_audio and tmp_audio.exists():
        cmd += ['-map', '2:a:0', '-c:a', 'aac', '-b:a', '128k']
    else:
        cmd += ['-an']

    cmd += [
        '-t', f'{duration_sec:.2f}',
        '-c:v', 'libx264',
        '-pix_fmt', 'yuv420p',
        '-preset', 'veryfast',
        '-crf', '22',
        '-movflags', '+faststart',
        str(out_path),
    ]

    try:
        proc = subprocess.run(cmd, timeout=90, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if proc.returncode != 0 or not out_path.exists():
            logger.warning('FFmpeg Clean Gameplay erro %s: %s', proc.returncode, proc.stderr.decode('utf-8', errors='replace')[-300:])
            return None
        return {
            'mp4_path': str(out_path),
            'title': hook_title,
            'cta': cta_pill,
            'script': spoken_script,
            'clip_used': clip_path.name,
        }
    except Exception:
        logger.warning('Falha ao gerar vídeo Gameplay Tela Cheia Limpa.', exc_info=True)
        return None
    finally:
        tmp_overlay.unlink(missing_ok=True)
        if tmp_audio and tmp_audio.exists():
            tmp_audio.unlink(missing_ok=True)


def _get_daily_episode_number():
    """Retorna número sequencial de episódio da série diária (ex.: Episódio #27)."""
    today = timezone.localdate()
    try:
        from datetime import date
        delta = (today - date(2026, 12, 1)).days + 1
        return max(1, delta)
    except Exception:
        return 1


def _build_clean_tiktok_caption(headline, question, extra_tags=''):
    """
    Monta legenda limpa e otimizada para o TikTok:
    - Sem URLs externas (links não são clicáveis no TikTok e derrubam alcance)
    - Pergunta direta para comentários + aviso de link na bio + 4-5 hashtags nichadas
    """
    tags_raw = f'#achadinhos #ofertas #promocao #garimpodeofertas {extra_tags}'.split()
    unique_tags = []
    for t in tags_raw:
        if t.startswith('#') and t.lower() not in {x.lower() for x in unique_tags}:
            unique_tags.append(t)
    tags_str = ' '.join(unique_tags[:6])
    return (
        f'{headline}\n'
        f'{question}\n'
        f'🔗 Todos os links verificados estão no link da bio!\n'
        f'👉 Segue o perfil para ver os achados reais de amanhã.\n\n'
        f'{tags_str}'
    )


def _prepare_offer_visual_item(off):
    from PIL import Image

    raw_bytes = _download_image_bytes(off.get('thumbnail') or '')
    if not raw_bytes:
        return None
    try:
        img = Image.open(io.BytesIO(raw_bytes)).convert('RGBA')
    except Exception:
        return None
    price_val = float(off.get('price') or 0)
    orig_val = float(off.get('original_price') or 0) if off.get('original_price') else None
    disc = int(off.get('discount_pct') or 0)
    if not disc and orig_val and orig_val > price_val > 0:
        disc = round(((orig_val - price_val) / orig_val) * 100)
    savings = (orig_val - price_val) if (orig_val and orig_val > price_val) else 0
    return {
        'id': str(off.get('id') or ''),
        'img': img,
        'title': _clean_short_product_name(off.get('title') or '', max_len=48),
        'price': price_val,
        'orig': orig_val,
        'disc': disc,
        'savings': savings,
        'store': (off.get('store_label') or '').strip(),
        'coupon': (off.get('coupon') or '').strip(),
        'category': (off.get('category') or 'other').strip().lower(),
    }


def _make_blurred_bg(pil_rgba, width=1080, height=1920, overlay_alpha=178):
    from PIL import Image, ImageFilter, ImageOps

    rgb_full = Image.new('RGB', pil_rgba.size, (18, 24, 38))
    rgb_full.paste(pil_rgba, mask=pil_rgba.split()[3])
    bg = ImageOps.fit(rgb_full, (width, height), method=Image.Resampling.LANCZOS)
    bg = bg.filter(ImageFilter.GaussianBlur(radius=58)).convert('RGBA')
    ov = Image.new('RGBA', (width, height), (10, 14, 26, overlay_alpha))
    return Image.alpha_composite(bg, ov).convert('RGB')


def _make_rounded_product_card(pil_rgba, size=620, radius=40):
    from PIL import Image, ImageDraw, ImageOps

    box = Image.new('RGB', (size, size), (255, 255, 255))
    cp = pil_rgba.copy()
    cp.thumbnail((size - 48, size - 48), Image.Resampling.LANCZOS)
    box.paste(cp, ((size - cp.width) // 2, (size - cp.height) // 2), cp)
    mask = Image.new('L', (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size, size], radius=radius, fill=255)
    return box, mask


def generate_battle_comparison_video(
    offer_a,
    offer_b,
    brand_name='GARIMPO DE OFERTAS',
    output_dir=None,
    filename_prefix='battle_1v1',
    fps=20,
    enable_voice=True,
):
    """
    Gera vídeo curto 1080x1920 (~20-26s) no formato BATALHA 1v1 ("A vs B — Qual vale mais?"):
    - 100% nicho de achadinhos/economia (sem Minecraft), focado em comentários e novos seguidores.
    - Ato 1: Duelo A vs B (sem revelar preços ainda — segura retenção!)
    - Ato 2: Revelação Opção A (preço antigo -> novo + economia)
    - Ato 3: Revelação Opção B (preço antigo -> novo + economia)
    - Ato 4: Comparativo lado a lado + CTA de comentário ("Comenta A ou B") + Seguir o perfil!
    """
    ffmpeg_exe = _get_ffmpeg_executable()
    if not ffmpeg_exe or not offer_a or not offer_b:
        return None
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None

    item_a = _prepare_offer_visual_item(offer_a)
    item_b = _prepare_offer_visual_item(offer_b)
    if not item_a or not item_b:
        return None

    sav_a_txt = f' com economia de {_price_spoken(item_a["savings"])}' if item_a['savings'] >= 15 else ''
    sav_b_txt = f' economizando {_price_spoken(item_b["savings"])}' if item_b['savings'] >= 15 else ''
    script_text = (
        'Duelo de achadinhos de hoje! Qual desses dois vale mais a pena pelo preço? '
        f'Na opção A: {item_a["title"]}, saindo por apenas {_price_spoken(item_a["price"])}{sav_a_txt}! '
        f'E na opção B: {item_b["title"]}, por apenas {_price_spoken(item_b["price"])}{sav_b_txt}! '
        'Se você só pudesse levar um hoje, qual escolhia? Comenta A ou B aqui embaixo e já segue o perfil pra não perder o duelo de amanhã!'
    )

    duration_sec = 21.0
    tmp_audio = None
    has_audio = False
    if enable_voice:
        try:
            tmp_dir = Path(tempfile.gettempdir()) / 'santana_shorts_tts'
            tmp_dir.mkdir(parents=True, exist_ok=True)
            adig = hashlib.md5(script_text.encode('utf-8')).hexdigest()[:10]
            tmp_audio = tmp_dir / f'battle_voice_{adig}.mp3'
            if _generate_voiceover_mp3(script_text, tmp_audio, rate='+8%'):
                adur = _probe_audio_duration(ffmpeg_exe, tmp_audio)
                if adur > 4.0:
                    duration_sec = max(18.0, min(30.0, adur + 0.7))
                    has_audio = True
        except Exception:
            has_audio = False

    W, H = 1080, 1920
    total_frames = int(duration_sec * fps)
    t_intro = duration_sec * 0.19
    t_a = duration_sec * 0.48
    t_b = duration_sec * 0.77

    bg_a = _make_blurred_bg(item_a['img'], W, H)
    bg_b = _make_blurred_bg(item_b['img'], W, H)
    card_a, mask_a = _make_rounded_product_card(item_a['img'], size=620, radius=40)
    card_b, mask_b = _make_rounded_product_card(item_b['img'], size=620, radius=40)
    mini_a, mini_mask_a = _make_rounded_product_card(item_a['img'], size=420, radius=32)
    mini_b, mini_mask_b = _make_rounded_product_card(item_b['img'], size=420, radius=32)

    font_big = _load_font(58, bold=True)
    font_vs = _load_font(74, bold=True)
    font_hook = _load_font(44, bold=True)
    font_title = _load_font(42, bold=True)
    font_old = _load_font(38, bold=False)
    font_now = _load_font(96, bold=True)
    font_mini_price = _load_font(54, bold=True)
    font_save = _load_font(34, bold=True)
    font_cta = _load_font(36, bold=True)
    font_sub = _load_font(28, bold=True)

    digest = hashlib.md5(f'battle_v1|{item_a["id"]}|{item_b["id"]}'.encode('utf-8')).hexdigest()[:12]
    out_base = Path(output_dir) if output_dir else Path(settings.BASE_DIR) / 'media' / 'videos'
    out_base.mkdir(parents=True, exist_ok=True)
    out_path = out_base / f'{filename_prefix}_{digest}.mp4'

    cmd = [
        ffmpeg_exe, '-y', '-loglevel', 'error',
        '-f', 'rawvideo', '-vcodec', 'rawvideo', '-s', f'{W}x{H}',
        '-pix_fmt', 'rgb24', '-r', str(fps), '-i', '-',
    ]
    if has_audio and tmp_audio and tmp_audio.exists():
        cmd += ['-i', str(tmp_audio), '-c:a', 'aac', '-b:a', '128k', '-shortest']
    else:
        cmd += ['-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=44100', '-c:a', 'aac', '-b:a', '96k', '-shortest']
    cmd += ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-preset', 'veryfast', '-crf', '23', '-movflags', '+faststart', str(out_path)]

    def _draw_centered(draw, text, y, font, fill=(255, 255, 255)):
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        draw.text(((W - tw) // 2, y), text, font=font, fill=fill)

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for f_idx in range(total_frames):
            t = f_idx / float(fps)
            if t < t_intro or t >= t_b:
                frame = bg_a.copy()
                draw = ImageDraw.Draw(frame)
                is_final = t >= t_b
                header_bg = (16, 185, 129) if is_final else (234, 88, 12)
                draw.rounded_rectangle([70, 95, W - 70, 195], radius=28, fill=header_bg)
                _draw_centered(
                    draw,
                    'QUAL VOCÊ LEVARIA? A OU B 👇' if is_final else 'DUELO DE ACHADINHOS 🔥',
                    118,
                    font_hook,
                    (255, 255, 255),
                )

                # Card A (esquerda) e Card B (direita)
                ax, ay = 80, 290
                bx, by = W - 80 - 420, 290
                draw.rounded_rectangle([ax - 10, ay - 10, ax + 430, ay + 430], radius=38, fill=(59, 130, 246))
                frame.paste(mini_a, (ax, ay), mini_mask_a)
                draw.rounded_rectangle([bx - 10, by - 10, bx + 430, by + 430], radius=38, fill=(245, 158, 11))
                frame.paste(mini_b, (bx, by), mini_mask_b)

                # Etiquetas A e B
                draw.rounded_rectangle([ax + 120, ay + 455, ax + 300, ay + 520], radius=22, fill=(37, 99, 235))
                draw.text((ax + 145, ay + 468), 'OPÇÃO A', font=font_sub, fill=(255, 255, 255))
                draw.rounded_rectangle([bx + 120, by + 455, bx + 300, by + 520], radius=22, fill=(217, 119, 6))
                draw.text((bx + 145, by + 468), 'OPÇÃO B', font=font_sub, fill=(255, 255, 255))

                # Selo VS central
                draw.ellipse([W // 2 - 68, 430, W // 2 + 68, 566], fill=(220, 38, 38), outline=(255, 255, 255), width=6)
                _draw_centered(draw, 'VS', 456, font_vs, (255, 255, 255))

                if is_final:
                    draw.text((ax + 40, 860), _format_brl(item_a['price']), font=font_mini_price, fill=(147, 197, 253))
                    draw.text((bx + 40, 860), _format_brl(item_b['price']), font=font_mini_price, fill=(253, 224, 71))
                    for line_idx, ln in enumerate(textwrap.wrap(item_a['title'], 19)[:2]):
                        draw.text((ax + 10, 945 + line_idx * 38), ln, font=font_sub, fill=(226, 232, 240))
                    for line_idx, ln in enumerate(textwrap.wrap(item_b['title'], 19)[:2]):
                        draw.text((bx + 10, 945 + line_idx * 38), ln, font=font_sub, fill=(226, 232, 240))

                    draw.rounded_rectangle([70, 1160, W - 70, 1460], radius=32, fill=(15, 23, 42), outline=(16, 185, 129), width=5)
                    _draw_centered(draw, 'COMENTA "A" OU "B" AQUI 👇', 1205, font_hook, (255, 255, 255))
                    _draw_centered(draw, '👉 SEGUE O PERFIL PRO DUELO DE AMANHÃ!', 1295, font_cta, (52, 211, 153))
                    _draw_centered(draw, 'Links verificados na bio · ' + brand_name.upper(), 1380, font_sub, (203, 213, 225))
                else:
                    _draw_centered(draw, 'QUAL VALE MAIS A PENA?', 930, font_big, (255, 255, 255))
                    _draw_centered(draw, 'Espera ver os preços agora 👀', 1030, font_hook, (253, 224, 71))
            else:
                is_a = t < t_a
                cur = item_a if is_a else item_b
                frame = (bg_a if is_a else bg_b).copy()
                card_img, card_mask = (card_a, mask_a) if is_a else (card_b, mask_b)
                accent = (37, 99, 235) if is_a else (217, 119, 6)
                badge_txt = 'OPÇÃO A' if is_a else 'OPÇÃO B'
                draw = ImageDraw.Draw(frame)

                draw.rounded_rectangle([280, 95, W - 280, 185], radius=28, fill=accent)
                _draw_centered(draw, badge_txt, 112, font_big, (255, 255, 255))

                cx, cy = (W - 620) // 2, 245
                draw.rounded_rectangle([cx - 12, cy - 12, cx + 632, cy + 632], radius=48, fill=accent)
                frame.paste(card_img, (cx, cy), card_mask)

                if cur['disc'] > 0:
                    draw.rounded_rectangle([cx + 24, cy + 24, cx + 250, cy + 98], radius=18, fill=(220, 38, 38))
                    draw.text((cx + 46, cy + 38), f'-{cur["disc"]}% OFF', font=font_cta, fill=(255, 255, 255))

                y_txt = 925
                for ln in textwrap.wrap(cur['title'], 28)[:2]:
                    _draw_centered(draw, ln, y_txt, font_title, (255, 255, 255))
                    y_txt += 56

                if cur['orig'] and cur['orig'] > cur['price']:
                    old_str = f'De {_format_brl(cur["orig"])}'
                    _draw_centered(draw, old_str, y_txt + 20, font_old, (203, 213, 225))
                    y_txt += 72

                _draw_centered(draw, _format_brl(cur['price']), y_txt + 10, font_now, (52, 211, 153))
                y_txt += 130

                if cur['savings'] >= 10:
                    draw.rounded_rectangle([180, y_txt, W - 180, y_txt + 72], radius=20, fill=(6, 95, 70))
                    _draw_centered(draw, f'Economia real de {_format_brl(cur["savings"])}', y_txt + 16, font_save, (255, 255, 255))

                if cur['store']:
                    _draw_centered(draw, f'Loja verificada: {cur["store"]}', 1540, font_sub, (203, 213, 225))

            # Barra de progresso no topo
            prog_w = int((f_idx / max(1, total_frames - 1)) * W)
            draw.rectangle([0, 0, prog_w, 12], fill=(16, 185, 129))
            proc.stdin.write(frame.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
        proc.wait(timeout=180)

    if out_path.exists() and out_path.stat().st_size > 10000:
        return str(out_path)
    return None


def generate_monetizable_top5_video(
    offers_list,
    episode_num=1,
    brand_name='GARIMPO DE OFERTAS',
    output_dir=None,
    filename_prefix='top5_monetize',
    fps=18,
    enable_voice=True,
):
    """
    Gera vídeo ORIGINAL vertical 1080x1920 com duração GARANTIDA acima de 61 segundos (62-75s),
    pronto para monetização no TikTok Creator Rewards Program (>60s) e YouTube:
    - Série numerada ("GARIMPO REAL · EPISÓDIO #N") para construir hábito e seguidores
    - Contagem regressiva #5 -> #4 -> #3 -> #2 -> #1 com análise real de economia e legenda dinâmica
    - Sem gameplay reciclado (100% conteúdo original de curadoria e análise de preços)
    """
    ffmpeg_exe = _get_ffmpeg_executable()
    if not ffmpeg_exe or not offers_list or len(offers_list) < 5:
        return None
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None

    loaded = []
    for off in offers_list:
        it = _prepare_offer_visual_item(off)
        if it:
            loaded.append(it)
        if len(loaded) >= 5:
            break
    if len(loaded) < 5:
        return None

    # Ordem regressiva #5 -> #1 (o maior destaque fica pro final!)
    countdown = [(5, loaded[4]), (4, loaded[3]), (3, loaded[2]), (2, loaded[1]), (1, loaded[0])]
    max_disc = max(it['disc'] for it in loaded)
    total_savings = sum(it['savings'] for it in loaded if it['savings'] > 0)

    # Roteiro completo e conversacional (~62-72 segundos em ritmo natural)
    spoken_blocks = [
        (
            f'Garimpo Real, episódio {episode_num}! Eu separei hoje cinco achados com desconto de verdade, '
            f'chegando até {max_disc} por cento de desconto, e o primeiro lugar tá inacreditável. Fica até o final!'
        )
    ]
    for rank, it in countdown:
        store_part = f' {_store_prep(it["store"])}' if it['store'] else ''
        if it['orig'] and it['savings'] >= 15:
            price_detail = (
                f'Ele estava saindo por {_price_spoken(it["orig"])}, mas hoje caiu para apenas '
                f'{_price_spoken(it["price"])}. Isso dá uma economia real de {_price_spoken(it["savings"])} no seu bolso!'
            )
        else:
            price_detail = f'Hoje está saindo por apenas {_price_spoken(it["price"])}, um excelente custo-benefício!'
        coupon_detail = f' E usando o cupom {it["coupon"]} fica ainda melhor.' if it['coupon'] else ''
        rank_intro = {
            5: 'Começando pelo número cinco:',
            4: 'Em quarto lugar da nossa lista:',
            3: 'Abrindo o pódio em terceiro lugar:',
            2: 'Em segundo lugar, quase no topo:',
            1: 'E em primeiro lugar, o maior achado de hoje:',
        }[rank]
        spoken_blocks.append(f'{rank_intro} {it["title"]}{store_part}. {price_detail}{coupon_detail}')

    closing_savings = (
        f' Somando os cinco produtos, são mais de {_price_spoken(total_savings)} em economia real!'
        if total_savings >= 100 else ''
    )
    spoken_blocks.append(
        f'Esse foi o Top cinco do episódio {episode_num}!{closing_savings} '
        f'Qual desses cinco você levaria pra casa hoje? Comenta o número aqui embaixo, '
        f'confere os links verificados na bio e já segue o perfil pra não perder o episódio {episode_num + 1} amanhã!'
    )

    full_script = ' '.join(spoken_blocks)

    # Duração mínima garantida de 62.5 segundos (requisito >60s do TikTok Creator Rewards)
    duration_sec = 63.0
    tmp_audio = None
    has_audio = False
    if enable_voice:
        try:
            tmp_dir = Path(tempfile.gettempdir()) / 'santana_shorts_tts'
            tmp_dir.mkdir(parents=True, exist_ok=True)
            adig = hashlib.md5(full_script.encode('utf-8')).hexdigest()[:10]
            tmp_audio = tmp_dir / f'top5_voice_{adig}.mp3'
            if _generate_voiceover_mp3(full_script, tmp_audio, rate='+2%'):
                adur = _probe_audio_duration(ffmpeg_exe, tmp_audio)
                if adur > 15.0:
                    duration_sec = max(62.5, min(85.0, adur + 1.2))
                    has_audio = True
        except Exception:
            has_audio = False

    W, H = 1080, 1920
    total_frames = int(duration_sec * fps)

    # Divisão proporcional dos 7 atos: Intro (10%) + 5 itens (15.5% cada) + Encerramento (12.5%)
    t_intro_end = duration_sec * 0.10
    item_span = duration_sec * 0.155
    t_closing_start = t_intro_end + item_span * 5

    bgs = [_make_blurred_bg(it['img'], W, H) for it in loaded]
    cards = [_make_rounded_product_card(it['img'], size=620, radius=42) for it in loaded]
    minis = [_make_rounded_product_card(it['img'], size=240, radius=24) for it in loaded]

    font_ep = _load_font(34, bold=True)
    font_big = _load_font(58, bold=True)
    font_rank = _load_font(54, bold=True)
    font_title = _load_font(44, bold=True)
    font_old = _load_font(40, bold=False)
    font_now = _load_font(102, bold=True)
    font_save = _load_font(36, bold=True)
    font_sub_box = _load_font(32, bold=True)
    font_mini = _load_font(28, bold=True)

    digest = hashlib.md5(
        f'top5_v1|ep{episode_num}|{"|".join(it["id"] for it in loaded)}'.encode('utf-8')
    ).hexdigest()[:12]
    out_base = Path(output_dir) if output_dir else Path(settings.BASE_DIR) / 'media' / 'videos'
    out_base.mkdir(parents=True, exist_ok=True)
    out_path = out_base / f'{filename_prefix}_{digest}.mp4'

    cmd = [
        ffmpeg_exe, '-y', '-loglevel', 'error',
        '-f', 'rawvideo', '-vcodec', 'rawvideo', '-s', f'{W}x{H}',
        '-pix_fmt', 'rgb24', '-r', str(fps), '-i', '-',
    ]
    if has_audio and tmp_audio and tmp_audio.exists():
        # apad garante que o áudio nunca corte o vídeo antes dos 62.5s mínimos
        cmd += ['-i', str(tmp_audio), '-af', 'apad', '-c:a', 'aac', '-b:a', '128k', '-shortest']
    else:
        cmd += ['-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=44100', '-c:a', 'aac', '-b:a', '96k', '-shortest']
    cmd += ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-preset', 'veryfast', '-crf', '24', '-movflags', '+faststart', str(out_path)]

    def _draw_centered(draw, text, y, font, fill=(255, 255, 255)):
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        draw.text(((W - tw) // 2, y), text, font=font, fill=fill)

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for f_idx in range(total_frames):
            t = f_idx / float(fps)
            if t < t_intro_end or t >= t_closing_start:
                is_closing = t >= t_closing_start
                frame = bgs[0].copy()
                draw = ImageDraw.Draw(frame)

                draw.rounded_rectangle([160, 95, W - 160, 170], radius=24, fill=(234, 88, 12))
                _draw_centered(draw, f'GARIMPO REAL · EPISÓDIO #{episode_num}', 112, font_ep, (255, 255, 255))

                _draw_centered(
                    draw,
                    'QUAL DO TOP 5 VOCÊ LEVARIA?' if is_closing else 'TOP 5 ACHADOS DE HOJE 🔥',
                    215,
                    font_big,
                    (255, 255, 255),
                )
                if not is_closing and max_disc > 0:
                    _draw_centered(draw, f'Descontos reais de até -{max_disc}% OFF 👇', 295, font_save, (253, 224, 71))

                # Grade 3 em cima + 2 embaixo com as 5 miniaturas
                positions = [
                    (90, 400), (420, 400), (750, 400),
                    (255, 760), (585, 760),
                ]
                for idx_m, (mx, my) in enumerate(positions):
                    m_img, m_mask = minis[idx_m]
                    border_col = (245, 158, 11) if idx_m == 0 else (226, 232, 240)
                    draw.rounded_rectangle([mx - 8, my - 8, mx + 248, my + 248], radius=30, fill=border_col)
                    frame.paste(m_img, (mx, my), m_mask)
                    draw.rounded_rectangle([mx + 8, my + 8, mx + 82, my + 56], radius=12, fill=(15, 23, 42))
                    draw.text((mx + 22, my + 16), f'#{idx_m + 1}', font=font_mini, fill=(253, 224, 71))
                    if is_closing:
                        p_str = _format_brl(loaded[idx_m]['price'])
                        draw.rounded_rectangle([mx + 10, my + 258, mx + 230, my + 306], radius=12, fill=(6, 95, 70))
                        draw.text((mx + 34, my + 266), p_str, font=font_mini, fill=(255, 255, 255))

                draw.rounded_rectangle([65, 1170, W - 65, 1510], radius=32, fill=(15, 23, 42), outline=(16, 185, 129), width=5)
                if is_closing:
                    _draw_centered(draw, 'COMENTA 1, 2, 3, 4 OU 5 AQUI 👇', 1215, font_title, (255, 255, 255))
                    _draw_centered(draw, f'👉 SEGUE PRO EPISÓDIO #{episode_num + 1} AMANHÃ!', 1305, font_save, (52, 211, 153))
                    _draw_centered(draw, 'Links verificados no link da bio', 1405, font_sub_box, (203, 213, 225))
                else:
                    _draw_centered(draw, 'O #1 TÁ ABSURDO DE BARATO 😱', 1240, font_title, (52, 211, 153))
                    _draw_centered(draw, 'Análise real de preço e economia · Fica até o final!', 1345, font_sub_box, (226, 232, 240))
            else:
                slot = min(4, max(0, int((t - t_intro_end) / item_span)))
                rank_num, cur = countdown[slot]
                orig_idx = 5 - rank_num
                frame = bgs[orig_idx].copy()
                card_img, card_mask = cards[orig_idx]
                draw = ImageDraw.Draw(frame)

                # Cabeçalho da série + posição no ranking
                draw.rounded_rectangle([60, 70, 560, 140], radius=20, fill=(15, 23, 42))
                draw.text((88, 86), f'GARIMPO REAL · EP. #{episode_num}', font=font_mini, fill=(226, 232, 240))

                badge_col = (245, 158, 11) if rank_num == 1 else (37, 99, 235)
                draw.rounded_rectangle([W - 320, 62, W - 60, 148], radius=24, fill=badge_col)
                draw.text((W - 285, 76), f'TOP #{rank_num}', font=font_rank, fill=(255, 255, 255))

                cx, cy = (W - 620) // 2, 210
                draw.rounded_rectangle([cx - 12, cy - 12, cx + 632, cy + 632], radius=48, fill=badge_col)
                frame.paste(card_img, (cx, cy), card_mask)

                if cur['disc'] > 0:
                    draw.rounded_rectangle([cx + 24, cy + 24, cx + 255, cy + 98], radius=18, fill=(220, 38, 38))
                    draw.text((cx + 46, cy + 38), f'-{cur["disc"]}% OFF', font=font_save, fill=(255, 255, 255))

                y_txt = 885
                for ln in textwrap.wrap(cur['title'], 27)[:2]:
                    _draw_centered(draw, ln, y_txt, font_title, (255, 255, 255))
                    y_txt += 58

                local_t = (t - t_intro_end) - (slot * item_span)
                # Revela preço após 2.0s de curiosidade em cada item
                if local_t >= 2.0:
                    if cur['orig'] and cur['orig'] > cur['price']:
                        _draw_centered(draw, f'De {_format_brl(cur["orig"])}', y_txt + 16, font_old, (203, 213, 225))
                        y_txt += 66
                    _draw_centered(draw, _format_brl(cur['price']), y_txt + 6, font_now, (52, 211, 153))
                    y_txt += 130
                    if cur['savings'] >= 10:
                        draw.rounded_rectangle([150, y_txt, W - 150, y_txt + 72], radius=20, fill=(6, 95, 70))
                        _draw_centered(draw, f'Economia real de {_format_brl(cur["savings"])}', y_txt + 16, font_save, (255, 255, 255))
                else:
                    draw.rounded_rectangle([180, y_txt + 40, W - 180, y_txt + 135], radius=24, fill=(30, 41, 59))
                    _draw_centered(draw, 'QUANTO VOCÊ ACHA QUE CUSTA? 👀', y_txt + 68, font_sub_box, (253, 224, 71))

                # Legenda dinâmica no rodapé
                sub_phrase = (
                    f'Loja verificada: {cur["store"]} · Link na bio'
                    if cur['store'] else 'Link verificado na bio · ' + brand_name
                )
                draw.rounded_rectangle([70, 1520, W - 70, 1610], radius=22, fill=(15, 23, 42))
                _draw_centered(draw, sub_phrase, 1546, font_sub_box, (226, 232, 240))

            # Barra de progresso no topo
            prog_w = int((f_idx / max(1, total_frames - 1)) * W)
            draw.rectangle([0, 0, prog_w, 12], fill=(16, 185, 129))
            proc.stdin.write(frame.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
        proc.wait(timeout=300)

    if out_path.exists() and out_path.stat().st_size > 20000:
        return str(out_path)
    return None


def export_daily_short_videos(limit=3):
    """
    Gera vídeos curtos 1080x1920 MP4 (com narração PT-BR e visual em 3 atos)
    das melhores ofertas ativas, sem repetir produtos dos últimos 14 dias.
    """
    payload = build_vitrine_offers_payload(max_age_hours=48, limit=80)
    offers = payload.get('offers') or []
    featured = payload.get('featured_deals') or []

    recent_ids, recent_titles = _load_recent_video_history(days=14)

    pool = []
    seen_pool = set()
    for item in [*featured, *offers]:
        oid = str(item.get('id') or '')
        if not oid or oid in seen_pool or not item.get('thumbnail'):
            continue
        seen_pool.add(oid)
        pool.append(item)

    ranked = sorted(pool, key=_score_offer_for_short_video, reverse=True)

    candidates = []
    seen_today_titles = set()
    for item in ranked:
        oid = str(item.get('id') or '')
        tkey = _clean_short_product_name(item.get('title') or '', max_len=36).lower()
        if oid in recent_ids or (tkey and (tkey in recent_titles or tkey in seen_today_titles)):
            continue
        if _score_offer_for_short_video(item) < 0:
            continue
        seen_today_titles.add(tkey)
        candidates.append(item)
        if len(candidates) >= limit:
            break

    # Fallback suave se tudo já tiver sido usado recentemente
    if not candidates:
        candidates = [it for it in ranked if it.get('thumbnail')][:limit]

    today_str = timezone.localdate().isoformat()
    out_dir = Path(settings.BASE_DIR) / 'media' / 'videos' / today_str
    out_dir.mkdir(parents=True, exist_ok=True)
    brand = getattr(settings, 'AFFILIATE_BOT_VIP_GROUP_NAME', 'GARIMPO DE OFERTAS')
    base_url = (getattr(settings, 'AFFILIATE_BOT_VITRINE_BASE_URL', '') or '').strip().rstrip('/')
    vip_url = f'{base_url}/vip' if base_url else payload.get('vip_invite_link', '')

    manifest = []

    # Vídeo #1 do dia: formato TOP 3 TEMÁTICO (mesma categoria p/ público unificado no algoritmo!)
    category_meta = {
        'home': ('Casa e Cozinha', '🏠', '#casaecozinha #casa #cozinha'),
        'technology': ('Tecnologia', '📱', '#tecnologia #tech #eletronicos'),
        'beauty': ('Beleza', '✨', '#beleza #skincare #cuidados'),
        'fashion': ('Moda', '👗', '#moda #estilo #roupas'),
    }
    fresh_eligible = [
        it for it in ranked
        if str(it.get('id') or '') not in recent_ids
        and _clean_short_product_name(it.get('title') or '', max_len=36).lower() not in recent_titles
        and _score_offer_for_short_video(it) >= 0
    ]
    by_cat = {}
    for it in fresh_eligible:
        cat = (it.get('category') or 'other').strip().lower()
        if cat in category_meta:
            by_cat.setdefault(cat, []).append(it)

    chosen_cat = None
    top3_offers = []
    best_cat_score = -1
    for cat, items_cat in by_cat.items():
        if len(items_cat) >= 3:
            c_score = sum(_score_offer_for_short_video(x) for x in items_cat[:3])
            if c_score > best_cat_score:
                best_cat_score = c_score
                chosen_cat = cat
                top3_offers = items_cat[:3]

    if not top3_offers and len(candidates) >= 3:
        top3_offers = candidates[:3]

    if len(top3_offers) >= 3:
        cat_label, cat_emoji, cat_tags = category_meta.get(chosen_cat, ('', '😱', ''))
        top3_mp4 = generate_top3_engagement_video(
            offers_list=top3_offers,
            theme_title=cat_label or '3 ACHADINHOS QUE BAIXARAM HOJE',
            brand_name=brand,
            output_dir=out_dir,
            filename_prefix=f'00_top3_{chosen_cat or "geral"}_{today_str.replace("-", "")}',
        )
        if top3_mp4:
            max_price = max(float(o.get('price') or 0) for o in top3_offers)
            if cat_label:
                top3_title = f'Top 3 achadinhos de {cat_label} hoje! Qual você levaria? {cat_emoji}'
            elif max_price <= 100:
                top3_title = 'Top 3 achadinhos abaixo de R$ 100 hoje! Qual você levaria? 👇'
            elif max_price <= 250:
                top3_title = 'Top 3 achadinhos que baixaram muito hoje (o #1 é absurdo!) 😱'
            else:
                top3_title = '3 ofertas reais que caíram de preço hoje! Comenta 1, 2 ou 3 👇'

            links_block = '\n'.join(
                f'#{idx_l} {_clean_short_product_name(o["title"], 45)} ({_format_brl(o["price"])}): {build_vitrine_offer_url(o["id"]) or o.get("affiliate_url", "")}'
                for idx_l, o in enumerate(top3_offers, 1)
            )
            top3_caption = (
                f'{top3_title}\n'
                f'Qual dos 3 você compraria hoje? Comenta 1, 2 ou 3 aqui embaixo 👇\n\n'
                f'{links_block}\n\n'
                f'🔥 Entre grátis no Grupo VIP de ofertas: {vip_url}\n'
                f'#Shorts #achadinhos #top3 #ofertas #promocao {cat_tags} #garimpodeofertas'.replace('  ', ' ')
            )
            manifest.append({
                'offer_id': f'top3_{"_".join(str(o["id"]) for o in top3_offers)}',
                'format': 'top3_themed',
                'scheduled_time': '11:30',
                'title': top3_title,
                'short_title': top3_title,
                'store': f'Top 3 {cat_label}' if cat_label else 'Top 3 Ofertas',
                'price': top3_offers[0].get('price', 0),
                'discount_pct': max(int(o.get('discount_pct') or 0) for o in top3_offers),
                'mp4_path': top3_mp4,
                'vitrine_url': base_url or '',
                'vip_url': vip_url,
                'caption': top3_caption,
                'tiktok_caption': _build_clean_tiktok_caption(
                    top3_title,
                    'Qual dos 3 você compraria hoje? Comenta 1, 2 ou 3 aqui embaixo 👇',
                    extra_tags=f'#top3 {cat_tags}',
                ),
                'pinned_comment_suggestion': f'Qual desses 3 você compraria hoje: 1, 2 ou 3? 👇 (Todos os links estão na descrição e no Grupo VIP: {vip_url})',
            })

    # Vídeo #2 do dia (18:30): BATALHA 1v1 ("Qual vale mais a pena: A ou B?") — sem Minecraft, 100% engajamento/seguidores
    used_ids = {str(o.get('id') or '') for o in top3_offers}
    battle_pool = [it for it in fresh_eligible if str(it.get('id') or '') not in used_ids]
    if len(battle_pool) < 2:
        battle_pool = [it for it in ranked if it.get('thumbnail') and str(it.get('id') or '') not in used_ids]
    if len(battle_pool) < 2 and len(ranked) >= 2:
        battle_pool = [it for it in ranked if it.get('thumbnail')][:2]

    if limit >= 2 and len(manifest) < limit and len(battle_pool) >= 2:
        # Tenta parear 2 itens da mesma categoria; se não houver, pega os 2 mais bem pontuados
        offer_a, offer_b = battle_pool[0], battle_pool[1]
        for idx_a, cand_a in enumerate(battle_pool[:8]):
            cat_a = (cand_a.get('category') or '').strip().lower()
            if not cat_a or cat_a == 'other':
                continue
            partner = next(
                (c for c in battle_pool[idx_a + 1:15] if (c.get('category') or '').strip().lower() == cat_a),
                None,
            )
            if partner:
                offer_a, offer_b = cand_a, partner
                break

        battle_mp4 = generate_battle_comparison_video(
            offer_a=offer_a,
            offer_b=offer_b,
            brand_name=brand,
            output_dir=out_dir,
            filename_prefix=f'02_battle_{today_str.replace("-", "")}',
        )
        if battle_mp4:
            used_ids.add(str(offer_a.get('id') or ''))
            used_ids.add(str(offer_b.get('id') or ''))
            name_a = _clean_short_product_name(offer_a.get('title') or '', 34)
            name_b = _clean_short_product_name(offer_b.get('title') or '', 34)
            battle_title = f'Duelo de hoje: {name_a} ou {name_b}? Comenta A ou B 👇'
            if len(battle_title) > 90:
                battle_title = 'Duelo de achadinhos hoje! Qual vale mais a pena: A ou B? 👇'
            url_a = build_vitrine_offer_url(offer_a['id']) or offer_a.get('affiliate_url', '')
            url_b = build_vitrine_offer_url(offer_b['id']) or offer_b.get('affiliate_url', '')
            battle_caption = (
                f'{battle_title}\n'
                f'Se só pudesse levar UM hoje, qual escolheria? Comenta A ou B 👇\n\n'
                f'🅰️ {name_a} ({_format_brl(offer_a["price"])}): {url_a}\n'
                f'🅱️ {name_b} ({_format_brl(offer_b["price"])}): {url_b}\n\n'
                f'🔥 Grupo VIP grátis: {vip_url}\n'
                f'#Shorts #achadinhos #duelo #ofertas #promocao #garimpodeofertas'
            )
            manifest.append({
                'offer_id': f'battle_{offer_a["id"]}_{offer_b["id"]}',
                'format': 'battle_1v1',
                'scheduled_time': '18:30',
                'title': battle_title,
                'short_title': battle_title,
                'store': 'Duelo A vs B',
                'price': min(float(offer_a.get('price') or 0), float(offer_b.get('price') or 0)),
                'discount_pct': max(int(offer_a.get('discount_pct') or 0), int(offer_b.get('discount_pct') or 0)),
                'mp4_path': battle_mp4,
                'vitrine_url': base_url or '',
                'vip_url': vip_url,
                'caption': battle_caption,
                'tiktok_caption': _build_clean_tiktok_caption(
                    battle_title,
                    'Qual desses dois você levaria hoje? Comenta A ou B aqui embaixo 👇',
                    extra_tags='#duelo #comparativo',
                ),
                'pinned_comment_suggestion': f'Qual você levaria hoje: A ({_format_brl(offer_a["price"])}) ou B ({_format_brl(offer_b["price"])})? Comenta aqui! 👇',
            })

    # Vídeo #3 do dia (21:00): TOP 5 MONETIZÁVEL (62-75s, 100% original p/ TikTok Creator Rewards >60s)
    if limit >= 3 and len(manifest) < limit:
        ep_num = _get_daily_episode_number()
        top5_pool = []
        seen_t5 = set()
        for it in [*fresh_eligible, *ranked]:
            oid = str(it.get('id') or '')
            if not oid or oid in seen_t5 or not it.get('thumbnail'):
                continue
            seen_t5.add(oid)
            top5_pool.append(it)
            if len(top5_pool) >= 5:
                break

        if len(top5_pool) >= 5:
            top5_mp4 = generate_monetizable_top5_video(
                offers_list=top5_pool,
                episode_num=ep_num,
                brand_name=brand,
                output_dir=out_dir,
                filename_prefix=f'03_top5_ep{ep_num}_{today_str.replace("-", "")}',
            )
            if top5_mp4:
                top5_title = f'Garimpo Real Ep. #{ep_num}: Top 5 maiores descontos de hoje! 🔥'
                links_t5 = '\n'.join(
                    f'#{i_t5} {_clean_short_product_name(o["title"], 44)} ({_format_brl(o["price"])}): {build_vitrine_offer_url(o["id"]) or o.get("affiliate_url", "")}'
                    for i_t5, o in enumerate(top5_pool, 1)
                )
                top5_caption = (
                    f'{top5_title}\n'
                    f'Qual dos 5 salvou seu bolso hoje? Comenta 1, 2, 3, 4 ou 5 👇\n\n'
                    f'{links_t5}\n\n'
                    f'🔥 Entre grátis no Grupo VIP de ofertas: {vip_url}\n'
                    f'#Shorts #garimporeal #top5 #achadinhos #ofertas #promocao #garimpodeofertas'
                )
                manifest.append({
                    'offer_id': f'top5_ep{ep_num}_{"_".join(str(o["id"]) for o in top5_pool)}',
                    'format': 'top5_monetize_60s',
                    'scheduled_time': '21:00',
                    'title': top5_title,
                    'short_title': top5_title,
                    'store': f'Top 5 Ep. #{ep_num}',
                    'price': top5_pool[0].get('price', 0),
                    'discount_pct': max(int(o.get('discount_pct') or 0) for o in top5_pool),
                    'mp4_path': top5_mp4,
                    'vitrine_url': base_url or '',
                    'vip_url': vip_url,
                    'caption': top5_caption,
                    'tiktok_caption': _build_clean_tiktok_caption(
                        top5_title,
                        f'Qual dos 5 você levaria hoje? Comenta o número e segue pro Ep. #{ep_num + 1} amanhã! 👇',
                        extra_tags='#top5 #garimporeal',
                    ),
                    'pinned_comment_suggestion': f'Qual desses 5 você compraria hoje (1 a 5)? 👇 Segue o canal pro Episódio #{ep_num + 1} amanhã!',
                })

    manifest_path = out_dir / 'videos_manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return {
        'generated': len(manifest),
        'output_dir': str(out_dir),
        'manifest_path': str(manifest_path),
        'items': manifest,
    }
