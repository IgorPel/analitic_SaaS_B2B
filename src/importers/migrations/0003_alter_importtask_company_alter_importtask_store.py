import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('business', '0001_initial'),
        ('importers', '0002_alter_importtask_task_id'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.AlterField(
                    model_name='importtask',
                    name='company',
                    field=models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='import_tasks',
                        to='business.company',
                    ),
                ),
                migrations.AlterField(
                    model_name='importtask',
                    name='store',
                    field=models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='import_tasks',
                        to='business.store',
                    ),
                ),
            ],
        ),
    ]
