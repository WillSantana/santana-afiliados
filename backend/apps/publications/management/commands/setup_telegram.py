import asyncio

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.publications.telegram_dispatcher import (
    get_telegram_session_path,
    get_telegram_target_groups,
    is_telegram_group_match,
)


class Command(BaseCommand):
    help = 'Faz login na sua conta do Telegram (Telethon) e valida os grupos de destino configurados.'

    def handle(self, *args, **options):
        api_id = str(getattr(settings, 'TELEGRAM_API_ID', '') or '').strip()
        api_hash = str(getattr(settings, 'TELEGRAM_API_HASH', '') or '').strip()

        if not api_id.isdigit() or not api_hash:
            raise CommandError(
                'Configure TELEGRAM_API_ID e TELEGRAM_API_HASH no arquivo .env primeiro.\n'
                'Como obter (leva 1 minuto):\n'
                '  1. Acesse https://my.telegram.org e entre com seu numero do Telegram\n'
                '  2. Clique em "API development tools" e crie um app (ex.: SantanaAfiliados)\n'
                '  3. Copie api_id e api_hash para o .env e rode este comando novamente.'
            )

        session_path = get_telegram_session_path()
        target_groups = get_telegram_target_groups()

        async def _run():
            from telethon import TelegramClient

            client = TelegramClient(str(session_path), int(api_id), api_hash)
            await client.start()
            me = await client.get_me()
            self.stdout.write(
                self.style.SUCCESS(
                    f'\nConectado ao Telegram como: {me.first_name} (@{me.username or "sem_username"})'
                )
            )
            self.stdout.write(f'Sessao salva em: {session_path}.session\n')

            dialogs = await client.get_dialogs(limit=250)
            groups_and_channels = [
                (d.name or '', d.id)
                for d in dialogs
                if d.is_group or d.is_channel
            ]

            self.stdout.write('=== Conferencia dos grupos configurados ===')
            for expected in target_groups:
                found = next(
                    ((title, cid) for title, cid in groups_and_channels if is_telegram_group_match(title, expected)),
                    None,
                )
                if found:
                    self.stdout.write(
                        self.style.SUCCESS(f'  [OK] {expected} -> encontrado como "{found[0]}" (id={found[1]})')
                    )
                else:
                    self.stdout.write(
                        self.style.WARNING(
                            f'  [NAO ENCONTRADO] {expected} — verifique se sua conta ja entrou nesse grupo.'
                        )
                    )

            await client.disconnect()

        asyncio.run(_run())
        self.stdout.write(
            self.style.SUCCESS(
                '\nTudo pronto! A partir de agora o monitor envia automaticamente para o WhatsApp e para o Telegram.'
            )
        )
