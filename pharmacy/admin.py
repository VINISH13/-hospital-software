from django.contrib import admin

from .models import Medicine, StockTransaction


@admin.register(Medicine)
class MedicineAdmin(admin.ModelAdmin):
    list_display = ("name", "strength", "form", "unit_price", "stock_quantity", "reorder_level", "expiry_date", "is_active")
    search_fields = ("name", "generic_name")
    list_filter = ("form", "category", "is_active")


@admin.register(StockTransaction)
class StockTransactionAdmin(admin.ModelAdmin):
    list_display = ("created_at", "medicine", "type", "quantity", "reference", "user")
    list_filter = ("type",)
