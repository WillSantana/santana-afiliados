from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('publications', '0018_monthlydeliverysummary_aliexpress'),
    ]

    operations = [
        migrations.CreateModel(
            name='MetaAdsCampaignMetrics',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('campaign_id', models.CharField(default='120252638052040444', max_length=64, unique=True, verbose_name='ID da campanha Meta Ads')),
                ('ad_account_id', models.CharField(default='329830964423869', max_length=64, verbose_name='ID da conta de anúncios')),
                ('campaign_name', models.CharField(default='Garimpo de Ofertas - Grupo VIP (Tráfego)', max_length=160, verbose_name='Nome da campanha')),
                ('status', models.CharField(default='Em análise', max_length=32, verbose_name='Status no Meta Ads')),
                ('budget_total', models.DecimalField(decimal_places=2, default=49.99, max_digits=10, verbose_name='Saldo total investido (R$)')),
                ('daily_budget', models.DecimalField(decimal_places=2, default=10.0, max_digits=10, verbose_name='Orçamento diário (R$)')),
                ('amount_spent', models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name='Valor gasto (R$)')),
                ('impressions', models.PositiveIntegerField(default=0, verbose_name='Impressões')),
                ('reach', models.PositiveIntegerField(default=0, verbose_name='Alcance')),
                ('link_clicks', models.PositiveIntegerField(default=0, verbose_name='Cliques no link')),
                ('landing_page_views', models.PositiveIntegerField(default=0, verbose_name='Visualizações /vip')),
                ('ad1_clicks', models.PositiveIntegerField(default=0, verbose_name='Cliques AD01 (Banner)')),
                ('ad1_spent', models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name='Gasto AD01 (R$)')),
                ('ad2_clicks', models.PositiveIntegerField(default=0, verbose_name='Cliques AD02 (Vídeo 9:16)')),
                ('ad2_spent', models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name='Gasto AD02 (R$)')),
                ('notes', models.CharField(blank=True, default='', max_length=255, verbose_name='Observações')),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Métricas da Campanha Meta Ads',
                'verbose_name_plural': 'Métricas das Campanhas Meta Ads',
            },
        ),
    ]
