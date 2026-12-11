from django.contrib import admin

from .models import ModelEvaluation, TrainingRun

admin.site.register(TrainingRun)
admin.site.register(ModelEvaluation)
