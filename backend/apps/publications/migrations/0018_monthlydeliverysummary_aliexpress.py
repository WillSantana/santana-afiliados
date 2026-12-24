from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('publications', '0017_monthlydeliverysummary_revenue'),
    ]

    operations = [
        migrations.AddField(
            model_name='monthlydeliverysummary',
            name='sent_aliexpress',
            field=models.PositiveIntegerField(default=0, verbose_name='Envios AliExpress'),
        ),
        migrations.AddField(
            model_name='monthlydeliverysummary',
            name='revenue_aliexpress',
            field=models.DecimalField(
                decimal_places=2,
                default=0,
                max_digits=10,
                verbose_name='Comissão AliExpress (R$)',
            ),
        ),
    ]
