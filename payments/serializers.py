from rest_framework import serializers
from .models import AppForPayments

class AppForPaymentsSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppForPayments
        fields = ['id','amount', 'details', 'status', 'created_at']
