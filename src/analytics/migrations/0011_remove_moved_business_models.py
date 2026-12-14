from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('analytics', '0010_alter_models_table_for_business'),
        ('business', '0001_initial'),
        ('importers', '0003_alter_importtask_company_alter_importtask_store'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.DeleteModel(
                    name='OrderItem',
                ),
                migrations.DeleteModel(
                    name='Order',
                ),
                migrations.DeleteModel(
                    name='Product',
                ),
                migrations.DeleteModel(
                    name='Category',
                ),
                migrations.DeleteModel(
                    name='Customer',
                ),
                migrations.DeleteModel(
                    name='Store',
                ),
                migrations.DeleteModel(
                    name='Company',
                ),
            ],
        ),
    ]
