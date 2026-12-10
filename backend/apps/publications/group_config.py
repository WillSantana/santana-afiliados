import re

from django.conf import settings

from .models import WhatsAppGroup, WhatsAppGroupConfiguration, WhatsAppGroupRole

GROUP_JID_PATTERN = re.compile(r'^[\d-]+@g\.us$')


def get_whatsapp_groups():
    groups = list(
        WhatsAppGroup.objects.values(
            'id', 'name', 'jid', 'role', 'send_authorized', 'is_vip', 'category_filter'
        ).order_by('role', 'name')
    )
    if groups or WhatsAppGroupConfiguration.objects.filter(pk=1).exists():
        return groups

    source_name = getattr(settings, 'AFFILIATE_BOT_SOURCE_GROUP', '').strip()
    target_name = getattr(settings, 'AFFILIATE_BOT_TARGET_GROUP', '').strip()
    target_jid = getattr(settings, 'WHATSAPP_GROUP_ID', '').strip()
    if not GROUP_JID_PATTERN.fullmatch(target_jid):
        target_jid = None

    defaults = []
    if source_name:
        defaults.append({
            'id': None,
            'name': source_name,
            'jid': None,
            'role': WhatsAppGroupRole.SOURCE,
            'send_authorized': False,
            'is_vip': False,
            'category_filter': '',
        })
    if target_name:
        defaults.append({
            'id': None,
            'name': target_name,
            'jid': target_jid,
            'role': WhatsAppGroupRole.DESTINATION,
            'send_authorized': True,
            'is_vip': False,
            'category_filter': '',
        })
    return defaults


def get_source_group_names(groups=None):
    groups = groups if groups is not None else get_whatsapp_groups()
    return [
        group['name'].strip()
        for group in groups
        if group['role'] in (WhatsAppGroupRole.SOURCE, WhatsAppGroupRole.BOTH)
    ]


def get_source_group_name(groups=None):
    return next(iter(get_source_group_names(groups)), '')


def filter_groups_for_category(groups, category=None):
    """
    Filtra grupos de destino por micro-vertical (category_filter).
    - Grupos sem category_filter ('') recebem ofertas de todas as categorias.
    - Grupos com category_filter definido só recebem ofertas daquela categoria exata.
    """
    normalized_cat = (category or '').strip().lower()
    result = []
    for group in groups:
        if isinstance(group, dict):
            cat_filter = (group.get('category_filter') or '').strip().lower()
            if not cat_filter or (normalized_cat and cat_filter == normalized_cat):
                result.append(group)
        else:
            result.append(group)
    return result


def filter_groups_by_channel_mode(groups, channel_mode='all'):
    """
    Filtra grupos de destino para Blindagem de Escala (Fase 3):
    - 'all': todos os destinos (comportamento padrão)
    - 'vip-only': apenas grupos VIP próprios (chip dedicado para tráfego pago)
    - 'open-only': apenas grupos abertos (chip separado para captação orgânica)
    """
    mode = (channel_mode or 'all').strip().lower()
    if mode not in ('vip-only', 'open-only'):
        return list(groups)

    vip_name = (getattr(settings, 'AFFILIATE_BOT_VIP_GROUP_NAME', 'Garimpo de Ofertas') or '').strip().casefold()
    result = []
    for group in groups:
        if isinstance(group, dict):
            name = (group.get('name') or '').strip().casefold()
            is_vip = bool(group.get('is_vip')) or (bool(vip_name) and name == vip_name)
        else:
            name = str(group or '').strip().casefold()
            is_vip = bool(vip_name) and name == vip_name

        if mode == 'vip-only' and is_vip:
            result.append(group)
        elif mode == 'open-only' and not is_vip:
            result.append(group)
    return result


def get_destination_groups(groups=None, category=None, channel_mode='all'):
    groups = groups if groups is not None else get_whatsapp_groups()
    destinations = [
        group for group in groups
        if group['role'] in (WhatsAppGroupRole.DESTINATION, WhatsAppGroupRole.BOTH)
        and group.get('send_authorized', False)
    ]
    if channel_mode and channel_mode != 'all':
        destinations = filter_groups_by_channel_mode(destinations, channel_mode)
    if category is not None:
        return filter_groups_for_category(destinations, category)
    return destinations
