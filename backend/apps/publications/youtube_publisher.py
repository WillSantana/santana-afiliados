"""
Publicador automático de YouTube Shorts via YouTube Data API v3 (OAuth 2.0 oficial).
- Gratuito dentro da cota padrão diária do Google Cloud (10.000 unidades/dia; cada upload = 1.600 -> suporta até 6/dia, padrão 3/dia).
- Lê o manifest diário gerado por `video_generator.py` (`backend/media/videos/AAAA-MM-DD/videos_manifest.json`)
  e sobe apenas os MP4s ainda não enviados (`youtube_video_id` ausente), gravando o ID de volta para evitar duplicidade.
"""

import json
import logging
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

YOUTUBE_SCOPES = [
    'https://www.googleapis.com/auth/youtube.upload',
    'https://www.googleapis.com/auth/youtube.readonly',
    'https://www.googleapis.com/auth/youtube.force-ssl',
]


def get_youtube_client_secret_path():
    custom = (getattr(settings, 'YOUTUBE_CLIENT_SECRET_PATH', '') or '').strip()
    if custom:
        return Path(custom)
    return Path(settings.BASE_DIR) / 'client_secret.json'


def get_youtube_token_path():
    custom = (getattr(settings, 'YOUTUBE_TOKEN_PATH', '') or '').strip()
    if custom:
        return Path(custom)
    return Path(settings.BASE_DIR) / '.youtube_token.json'


def has_youtube_credentials():
    return get_youtube_token_path().exists()


def is_youtube_shorts_enabled():
    return bool(getattr(settings, 'YOUTUBE_SHORTS_ENABLED', True)) and has_youtube_credentials()


def _load_youtube_credentials():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    token_path = get_youtube_token_path()
    if not token_path.exists():
        return None
    creds = Credentials.from_authorized_user_file(str(token_path), YOUTUBE_SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding='utf-8')
    if not creds or not creds.valid:
        return None
    return creds


def authorize_youtube_oauth(port=8765):
    """
    Executa o fluxo OAuth Desktop uma única vez, salva `.youtube_token.json`
    e retorna os dados básicos do canal autenticado.
    """
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    secret_path = get_youtube_client_secret_path()
    if not secret_path.exists():
        raise FileNotFoundError(
            f'Arquivo client_secret.json não encontrado em: {secret_path}'
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(secret_path), YOUTUBE_SCOPES)
    creds = flow.run_local_server(
        port=port,
        prompt='consent',
        authorization_prompt_message='AUTH_URL: {url}',
        success_message='YouTube autorizado com sucesso! Pode fechar esta aba.',
        open_browser=True,
    )

    token_path = get_youtube_token_path()
    token_path.write_text(creds.to_json(), encoding='utf-8')

    youtube = build('youtube', 'v3', credentials=creds)
    resp = youtube.channels().list(part='snippet', mine=True).execute()
    items = resp.get('items') or []
    channel_title = items[0]['snippet']['title'] if items else 'Canal autenticado'
    channel_id = items[0]['id'] if items else ''
    return {
        'channel_id': channel_id,
        'channel_title': channel_title,
        'token_path': str(token_path),
    }


def _build_short_title(item):
    short_title = (item.get('short_title') or '').strip()
    discount = int(item.get('discount_pct') or 0)
    store = (item.get('store') or 'Oferta').strip()
    caption = (item.get('caption') or '').strip()
    first_line = caption.splitlines()[0].strip() if caption else ''
    if short_title:
        base = short_title
    elif first_line:
        base = first_line
    elif discount > 0:
        base = f'Achadinho com {discount}% OFF na {store}! Vale a pena?'
    else:
        base = f'Achadinho verificado na {store}! Confira o preço'

    suffix = ' #Shorts'
    max_base = 100 - len(suffix)
    if '#shorts' in base.lower():
        return base[:100]
    if len(base) > max_base:
        base = base[: max_base - 1].rstrip() + '…'
    return f'{base}{suffix}'


def _build_short_description(item):
    caption = (item.get('caption') or '').strip()
    vitrine_url = (item.get('vitrine_url') or '').strip()
    vip_url = (item.get('vip_url') or '').strip()
    lines = []
    if caption:
        lines.append(caption)
    if vitrine_url and vitrine_url not in caption:
        lines.append(f'🛒 Link da oferta: {vitrine_url}')
    if vip_url and vip_url not in caption:
        lines.append(f'🔥 Grupo VIP grátis: {vip_url}')
    if '#shorts' not in '\n'.join(lines).lower():
        lines.append('#Shorts #Achadinhos #Ofertas #Promocao #GarimpoDeOfertas')
    return '\n\n'.join(lines)[:4900]


def upload_short_video(
    mp4_path,
    title,
    description,
    tags=None,
    privacy_status=None,
):
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = _load_youtube_credentials()
    if not creds:
        raise RuntimeError('Credenciais do YouTube ausentes ou expiradas. Rode: python manage.py setup_youtube')

    path = Path(mp4_path)
    if not path.exists():
        raise FileNotFoundError(f'Vídeo MP4 não encontrado: {path}')

    privacy = (
        privacy_status
        or getattr(settings, 'YOUTUBE_SHORTS_PRIVACY', 'public')
        or 'public'
    ).strip().lower()
    if privacy not in ('public', 'unlisted', 'private'):
        privacy = 'public'

    youtube = build('youtube', 'v3', credentials=creds)
    body = {
        'snippet': {
            'title': title[:100],
            'description': description[:4900],
            'tags': tags or ['shorts', 'achadinhos', 'ofertas', 'promocao', 'desconto', 'garimpodeofertas'],
            'categoryId': '22',  # People & Blogs
            'defaultLanguage': 'pt',
        },
        'status': {
            'privacyStatus': privacy,
            'selfDeclaredMadeForKids': False,
        },
    }
    media = MediaFileUpload(str(path), mimetype='video/mp4', resumable=True)
    request = youtube.videos().insert(part='snippet,status', body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response.get('id', '')
    return {
        'video_id': video_id,
        'url': f'https://youtube.com/shorts/{video_id}' if video_id else '',
        'privacy': privacy,
    }


def post_first_comment(video_id, comment_text):
    """
    Posta automaticamente o 1º comentário de engajamento logo após publicar o Short
    (usando YouTube Data API v3 commentThreads.insert — requer escopo youtube.force-ssl).
    """
    from googleapiclient.discovery import build

    if not video_id or not (comment_text or '').strip():
        return {'ok': False, 'error': 'video_id ou comment_text vazio.'}

    creds = _load_youtube_credentials()
    if not creds:
        return {'ok': False, 'error': 'Credenciais do YouTube ausentes.'}

    try:
        youtube = build('youtube', 'v3', credentials=creds)
        body = {
            'snippet': {
                'videoId': video_id,
                'topLevelComment': {
                    'snippet': {
                        'textOriginal': str(comment_text).strip()[:1000],
                    }
                },
            }
        }
        resp = youtube.commentThreads().insert(part='snippet', body=body).execute()
        return {'ok': True, 'comment_id': resp.get('id', '')}
    except Exception as exc:
        logger.warning('Não foi possível postar o 1º comentário automático no vídeo %s: %s', video_id, exc)
        return {'ok': False, 'error': str(exc)}


def _build_first_comment_text(item):
    vip_url = (item.get('vip_url') or '').strip()
    vitrine_url = (item.get('vitrine_url') or '').strip()
    store = (item.get('store') or '').strip()
    caption = (item.get('caption') or '').strip()

    if store.lower() == 'gameplay':
        lines = ['🎮 E aí, qual é a sua resposta? Comenta aqui embaixo pra gente ver qual vence! 👇']
        if vip_url:
            lines.append(f'🔥 Curte achadinhos e cupons reais todo dia (Shopee, Mercado Livre e Amazon)? Entra grátis no nosso Grupo VIP: {vip_url}')
        return '\n\n'.join(lines)

    offer_id_str = str(item.get('offer_id') or '')
    if offer_id_str.startswith(('top3_', 'top5_')):
        offer_lines = [
            ln.strip() for ln in caption.splitlines()
            if ln.strip().startswith(('#1 ', '#2 ', '#3 ', '#4 ', '#5 '))
        ]
        lines = ['✅ Ofertas verificadas hoje no Garimpo de Ofertas (preços conferidos no momento da postagem):']
        if offer_lines:
            lines.append('\n'.join(offer_lines))
        if vip_url:
            lines.append(f'🔥 Grupo VIP grátis (cupons e alertas antes de acabar): {vip_url}')
        lines.append('👇 Qual você compraria hoje? Comenta o número e se inscreve pra não perder os achados de amanhã!')
        return '\n\n'.join(lines)

    if offer_id_str.startswith('battle_'):
        offer_lines = [
            ln.strip() for ln in caption.splitlines()
            if ln.strip().startswith(('🅰️', '🅱️'))
        ]
        lines = ['⚔️ Duelo de ofertas verificadas hoje no Garimpo de Ofertas:']
        if offer_lines:
            lines.append('\n'.join(offer_lines))
        if vip_url:
            lines.append(f'🔥 Grupo VIP grátis: {vip_url}')
        lines.append('👇 Qual venceu hoje: A ou B? Comenta aqui e já se inscreve pro duelo de amanhã!')
        return '\n\n'.join(lines)

    lines = ['✅ Oferta verificada hoje no Garimpo de Ofertas!']
    if vitrine_url:
        lines.append(f'🛒 Conferir preço atualizado na vitrine: {vitrine_url}')
    if vip_url:
        lines.append(f'🔥 Grupo VIP grátis com cupons todo dia: {vip_url}')
    lines.append('👇 Você pagaria esse valor hoje? Comenta SIM ou NÃO!')
    return '\n\n'.join(lines)


def _is_scheduled_slot_due(item):
    sched = (item.get('scheduled_time') or '').strip()
    if not sched or ':' not in sched:
        return True
    try:
        sh, sm = [int(x) for x in sched.split(':', 1)]
        local_now = timezone.localtime(timezone.now())
        return (local_now.hour * 60 + local_now.minute) >= (sh * 60 + sm)
    except ValueError:
        return True


def publish_daily_shorts(date_key=None, limit=None, privacy_status=None, respect_schedule=True):
    """
    Sobe até `limit` vídeos do `videos_manifest.json` do dia que ainda não tenham `youtube_video_id`,
    respeitando o horário de pico (`scheduled_time`: 11:30, 18:30, 21:00) para espaçar o alcance.
    """
    if not is_youtube_shorts_enabled():
        return {'uploaded': 0, 'skipped': 0, 'items': [], 'reason': 'not_configured'}

    day = date_key or timezone.localdate().isoformat()
    manifest_path = Path(settings.BASE_DIR) / 'media' / 'videos' / day / 'videos_manifest.json'
    if not manifest_path.exists():
        return {'uploaded': 0, 'skipped': 0, 'items': [], 'reason': 'no_manifest'}

    items = json.loads(manifest_path.read_text(encoding='utf-8'))
    max_uploads = max(1, int(limit or getattr(settings, 'YOUTUBE_SHORTS_DAILY_LIMIT', 3)))

    already_uploaded = sum(1 for item in items if item.get('youtube_video_id'))
    remaining = max(0, max_uploads - already_uploaded)
    if remaining <= 0:
        return {'uploaded': 0, 'skipped': len(items), 'items': [], 'reason': 'daily_limit_reached'}

    uploaded_results = []
    skipped = 0
    for item in items:
        if item.get('youtube_video_id'):
            skipped += 1
            continue
        if respect_schedule and not _is_scheduled_slot_due(item):
            skipped += 1
            continue
        if len(uploaded_results) >= remaining:
            break
        mp4_path = item.get('mp4_path') or ''
        if not mp4_path or not Path(mp4_path).exists():
            skipped += 1
            continue
        try:
            title = _build_short_title(item)
            description = _build_short_description(item)
            res = upload_short_video(
                mp4_path=mp4_path,
                title=title,
                description=description,
                privacy_status=privacy_status,
            )
            item['youtube_video_id'] = res['video_id']
            item['youtube_url'] = res['url']
            item['youtube_uploaded_at'] = timezone.now().isoformat()
            # Puxa automaticamente o 1º comentário de engajamento no Short recém-publicado
            comment_res = post_first_comment(res['video_id'], _build_first_comment_text(item))
            if comment_res.get('ok'):
                item['youtube_first_comment_id'] = comment_res.get('comment_id', '')
            manifest_path.write_text(
                json.dumps(items, ensure_ascii=False, indent=2),
                encoding='utf-8',
            )
            uploaded_results.append(res)
        except Exception as exc:
            logger.warning('Falha ao subir Short para YouTube (%s): %s', mp4_path, exc, exc_info=True)
            item['youtube_last_error'] = str(exc)
            manifest_path.write_text(
                json.dumps(items, ensure_ascii=False, indent=2),
                encoding='utf-8',
            )
            break

    return {
        'uploaded': len(uploaded_results),
        'skipped': skipped,
        'items': uploaded_results,
    }
