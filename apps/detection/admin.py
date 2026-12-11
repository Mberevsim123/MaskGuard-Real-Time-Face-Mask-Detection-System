from django.contrib import admin

from .models import DetectedFace, DetectionRecord, DetectionSession

admin.site.register(DetectionSession)
admin.site.register(DetectionRecord)
admin.site.register(DetectedFace)
