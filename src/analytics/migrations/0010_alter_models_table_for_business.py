from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('analytics', '0009_remove_importtask_company_remove_importtask_store_and_more'),
        ('importers', '0002_alter_importtask_task_id'),
    ]

    operations = [
        migrations.AlterModelTable(
            name='company',
            table='business_company',
        ),
        migrations.AlterModelTable(
            name='store',
            table='business_store',
        ),
        migrations.AlterModelTable(
            name='category',
            table='business_category',
        ),
        migrations.AlterModelTable(
            name='product',
            table='business_product',
        ),
        migrations.AlterModelTable(
            name='customer',
            table='business_customer',
        ),
        migrations.AlterModelTable(
            name='order',
            table='business_order',
        ),
        migrations.AlterModelTable(
            name='orderitem',
            table='business_orderitem',
        ),
    ]
