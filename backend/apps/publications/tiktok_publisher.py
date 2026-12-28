"""
Publicador automático de vídeos curtos no TikTok via API oficial
(TikTok Content Posting API v2 — https://open.tiktokapis.com/v2/).
- Envia automaticamente os vídeos gerados em backend/media/videos/<YYYY-MM-DD>/
  (até 3 vídeos/dia) sem navegador e sem CAPTCHA.
- Suporta tanto publicação direta (`direct`: /v2/post/publish/video/init/) quando o
  app tiver o escopo `video.publish` aprovado, quanto envio para a Caixa de Entrada /
  Rascunhos do app TikTok (`inbox`: /v2/post/publish/inbox/video/init/) via `video.upload`
  enquanto a auditoria estiver em análise.
- Renova automaticamente o access_token via refresh_token quando expira (HTTP 401).
"""

import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

TIKTOK_OAUTH_TOKEN_URL = 'https://open.tiktokapis.com/v2/oauth/token/'
TIKTOK_INBOX_INIT_URL = 'https://open.tiktokapis.com/v2/post/publish/inbox/video/init/'
TIKTOK_DIRECT_INIT_URL = 'https://open.tiktokapis.com/v2/post/publish/video/init/'
TIKTOK_STATUS_URL = 'https://open.tiktokapis.com/v2/post/publish/status/fetch/'


def _upsert_env_vars(updates: dict):
    """Atualiza ou adiciona chaves no arquivo .env na raiz do projeto e no os.environ."""
    env_path = Path(settings.BASE_DIR).parent / '.env'
    lines = env_path.read_text(encoding='utf-8').splitlines() if env_path.exists() else []
    remaining = {k: str(v) for k, v in updates.items() if v is not None}
    new_lines = []
    for line in lines:
        stripped = line.strip()
        replaced = False
        for key in list(remaining.keys()):
            if stripped.startswith(f'{key}='):
                new_lines.append(f'{key}={remaining.pop(key)}')
                replaced = True
                break
        if not replaced:
            new_lines.append(line)
    for key, val in remaining.items():
        new_lines.append(f'{key}={val}')
    env_path.write_text('\n'.join(new_lines) + '\n', encoding='utf-8')
    for k, v in updates.items():
        if v is not None:
            os.environ[k] = str(v)


def is_tiktok_autopost_enabled():
    return bool(getattr(settings, 'TIKTOK_AUTOPOST_ENABLED', False))


def has_tiktok_api_credentials():
    client_key = (getattr(settings, 'TIKTOK_CLIENT_KEY', '') or os.getenv('TIKTOK_CLIENT_KEY', '')).strip()
    access_token = (getattr(settings, 'TIKTOK_ACCESS_TOKEN', '') or os.getenv('TIKTOK_ACCESS_TOKEN', '')).strip()
    return bool(client_key and access_token)


def refresh_tiktok_access_token():
    """Renova TIKTOK_ACCESS_TOKEN usando TIKTOK_REFRESH_TOKEN."""
    client_key = (getattr(settings, 'TIKTOK_CLIENT_KEY', '') or os.getenv('TIKTOK_CLIENT_KEY', '')).strip()
    client_secret = (getattr(settings, 'TIKTOK_CLIENT_SECRET', '') or os.getenv('TIKTOK_CLIENT_SECRET', '')).strip()
    refresh_token = (getattr(settings, 'TIKTOK_REFRESH_TOKEN', '') or os.getenv('TIKTOK_REFRESH_TOKEN', '')).strip()
    if not client_key or not client_secret or not refresh_token:
        return None

    body = urllib.parse.urlencode({
        'client_key': client_key,
        'client_secret': client_secret,
        'grant_type': 'refresh_token',
        'refresh_token': refresh_token,
    }).encode('utf-8')
    req = urllib.request.Request(
        TIKTOK_OAUTH_TOKEN_URL,
        data=body,
        headers={'Content-Type': 'application/x-www-form-urlencoded'},
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode('utf-8', errors='replace'))
        new_access = (data.get('access_token') or '').strip()
        if new_access:
            updates = {'TIKTOK_ACCESS_TOKEN': new_access}
            if data.get('refresh_token'):
                updates['TIKTOK_REFRESH_TOKEN'] = str(data['refresh_token']).strip()
            _upsert_env_vars(updates)
            return new_access
    except Exception as exc:
        logger.warning('Falha ao renovar TIKTOK_ACCESS_TOKEN: %s', exc)
    return None


def _post_json_with_refresh(url, payload, access_token=None):
    token = (access_token or getattr(settings, 'TIKTOK_ACCESS_TOKEN', '') or os.getenv('TIKTOK_ACCESS_TOKEN', '')).strip()
    if not token:
        return {'ok': False, 'error': 'TIKTOK_ACCESS_TOKEN não configurado.'}

    def _do_req(tok):
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode('utf-8'),
            headers={
                'Authorization': f'Bearer {tok}',
                'Content-Type': 'application/json; charset=UTF-8',
            },
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode('utf-8', errors='replace'))

    try:
        return {'ok': True, 'data': _do_req(token)}
    except urllib.error.HTTPError as exc:
        if exc.code == 401 and not access_token:
            refreshed = refresh_tiktok_access_token()
            if refreshed:
                try:
                    return {'ok': True, 'data': _do_req(refreshed)}
                except Exception as exc2:
                    return {'ok': False, 'error': str(exc2)}
        err_body = ''
        try:
            err_body = exc.read().decode('utf-8', errors='replace')
        except Exception:
            pass
        return {'ok': False, 'error': f'HTTP {exc.code}: {err_body}'.strip()}
    except Exception as exc:
        return {'ok': False, 'error': str(exc)}


def upload_video_to_tiktok(mp4_path, caption='', mode=None, privacy_level='PUBLIC_TO_EVERYONE'):
    """
    Envia um arquivo MP4 local para o TikTok via Content Posting API v2 (FILE_UPLOAD).
    - mode='inbox' (padrão seguro antes da auditoria): envia para a Caixa de Entrada/Rascunhos do app TikTok.
    - mode='direct': publica diretamente no perfil (requer escopo `video.publish` aprovado).
    """
    video_file = Path(mp4_path)
    if not video_file.exists():
        return {'ok': False, 'error': f'Arquivo MP4 não encontrado: {mp4_path}'}

    video_bytes = video_file.read_bytes()
    video_size = len(video_bytes)
    if video_size <= 0:
        return {'ok': False, 'error': 'Arquivo MP4 vazio.'}

    publish_mode = (mode or getattr(settings, 'TIKTOK_POST_MODE', 'inbox') or 'inbox').strip().lower()
    if publish_mode == 'direct':
        init_url = TIKTOK_DIRECT_INIT_URL
        init_payload = {
            'post_info': {
                'title': str(caption or '')[:2200],
                'privacy_level': privacy_level,
                'disable_duet': False,
                'disable_comment': False,
                'disable_stitch': False,
            },
            'source_info': {
                'source': 'FILE_UPLOAD',
                'video_size': video_size,
                'chunk_size': video_size,
                'total_chunk_count': 1,
            },
        }
    else:
        init_url = TIKTOK_INBOX_INIT_URL
        init_payload = {
            'source_info': {
                'source': 'FILE_UPLOAD',
                'video_size': video_size,
                'chunk_size': video_size,
                'total_chunk_count': 1,
            },
        }

    init_res = _post_json_with_refresh(init_url, init_payload)
    if not init_res.get('ok'):
        return init_res

    body = init_res['data'] or {}
    err_obj = body.get('error') or {}
    if err_obj.get('code') not in (None, '', 'ok'):
        return {'ok': False, 'error': f"{err_obj.get('code')}: {err_obj.get('message')}"}

    data_obj = body.get('data') or {}
    upload_url = (data_obj.get('upload_url') or '').strip()
    publish_id = (data_obj.get('publish_id') or '').strip()
    if not upload_url:
        return {'ok': False, 'error': 'TikTok API não retornou upload_url.'}

    put_req = urllib.request.Request(
        upload_url,
        data=video_bytes,
        headers={
            'Content-Type': 'video/mp4',
            'Content-Length': str(video_size),
            'Content-Range': f'bytes 0-{video_size - 1}/{video_size}',
        },
        method='PUT',
    )
    try:
        with urllib.request.urlopen(put_req, timeout=120) as put_resp:
            status_code = getattr(put_resp, 'status', 200)
        if status_code not in (200, 201, 204):
            return {'ok': False, 'error': f'Upload PUT retornou HTTP {status_code}'}
    except Exception as exc:
        return {'ok': False, 'error': f'Falha ao enviar bytes do MP4 para o TikTok: {exc}'}

    return {
        'ok': True,
        'publish_id': publish_id,
        'mode': publish_mode,
    }


def _is_scheduled_slot_due(item):
    """Retorna True se o horário de pico do vídeo (ex.: '11:30', '18:30', '21:00') já chegou."""
    sched = (item.get('scheduled_time') or '').strip()
    if not sched or ':' not in sched:
        return True
    try:
        sh, sm = [int(x) for x in sched.split(':', 1)]
        local_now = timezone.localtime(timezone.now())
        return (local_now.hour * 60 + local_now.minute) >= (sh * 60 + sm)
    except ValueError:
        return True


def publish_pending_daily_tiktok_videos(max_uploads=3, respect_schedule=True):
    """
    Lê backend/media/videos/<YYYY-MM-DD>/videos_manifest.json e envia automaticamente
    os vídeos ainda não enviados ao TikTok, respeitando o horário de pico de cada vídeo
    (ex.: 11:30, 18:30, 21:00) para evitar canibalização de alcance.
    """
    if not is_tiktok_autopost_enabled() or not has_tiktok_api_credentials():
        return {'uploaded': 0, 'skipped': True, 'reason': 'TikTok Content Posting API não habilitada/configurada.'}

    today_key = timezone.localdate().isoformat()
    manifest_path = Path(settings.BASE_DIR) / 'media' / 'videos' / today_key / 'videos_manifest.json'
    if not manifest_path.exists():
        return {'uploaded': 0, 'skipped': True, 'reason': 'Manifesto de vídeos de hoje ainda não gerado.'}

    try:
        items = json.loads(manifest_path.read_text(encoding='utf-8')) or []
    except Exception as exc:
        return {'uploaded': 0, 'error': str(exc)}

    daily_limit = max(1, min(5, int(getattr(settings, 'TIKTOK_DAILY_LIMIT', max_uploads))))
    already_uploaded = sum(1 for it in items if it.get('tiktok_publish_id'))
    remaining_quota = max(0, daily_limit - already_uploaded)
    if remaining_quota <= 0:
        return {'uploaded': 0, 'already_uploaded': already_uploaded}

    uploaded_now = 0
    changed = False
    for item in items:
        if uploaded_now >= remaining_quota:
            break
        if item.get('tiktok_publish_id'):
            continue
        if respect_schedule and not _is_scheduled_slot_due(item):
            continue
        mp4_path = (item.get('mp4_path') or '').strip()
        if not mp4_path or not Path(mp4_path).exists():
            continue

        caption = (
            item.get('tiktok_caption')
            or item.get('caption')
            or item.get('short_title')
            or item.get('title')
            or ''
        ).strip()
        res = upload_video_to_tiktok(mp4_path, caption=caption)
        if res.get('ok'):
            item['tiktok_publish_id'] = res.get('publish_id') or 'uploaded'
            item['tiktok_mode'] = res.get('mode') or 'inbox'
            item['tiktok_uploaded_at'] = timezone.now().isoformat()
            item.pop('tiktok_last_error', None)
            uploaded_now += 1
            changed = True
            logger.info('TikTok API: vídeo "%s" enviado (%s).', item.get('title', '')[:60], item['tiktok_mode'])
        else:
            item['tiktok_last_error'] = str(res.get('error') or 'Erro desconhecido')[:300]
            changed = True
            logger.warning('TikTok API: falha ao enviar "%s": %s', item.get('title', '')[:60], item['tiktok_last_error'])

    if changed:
        manifest_path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding='utf-8')

    return {'uploaded': uploaded_now, 'already_uploaded': already_uploaded + uploaded_now}
