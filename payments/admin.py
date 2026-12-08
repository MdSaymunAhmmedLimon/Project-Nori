from django.contrib import admin

from rides.admin import ReadOnlyAdmin

from .models import DemoPrepayment, Payment, StripeEvent, Wallet, WalletTransaction


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdmin):
    list_display = ("ride", "amount", "currency", "method", "status", "commission_due_at", "commission_paid_at", "remittance_reference", "paid_at")
    list_filter = ("status", "method", "currency")
    actions = ["confirm_commission"]

    @admin.action(description="Confirm verified COD commission repayments", permissions=["change"])
    def confirm_commission(self, request, queryset):
        from django.utils import timezone
        queryset.filter(commission_due_at__isnull=False, commission_paid_at__isnull=True).exclude(remittance_reference="").update(commission_paid_at=timezone.now())

    def has_change_permission(self, request, obj=None):
        return request.user.has_perm("payments.change_payment")

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in self.model._meta.fields]


admin.site.register(StripeEvent, ReadOnlyAdmin)


@admin.register(Wallet)
class WalletAdmin(ReadOnlyAdmin):
    list_display = ("user", "balance", "currency")
    search_fields = ("user__username",)


@admin.register(WalletTransaction)
class WalletTransactionAdmin(ReadOnlyAdmin):
    list_display = ("wallet", "kind", "amount", "balance_after", "channel", "created_at")
    list_filter = ("kind", "channel")


@admin.register(DemoPrepayment)
class DemoPrepaymentAdmin(ReadOnlyAdmin):
    list_display = ("user", "quote", "method", "amount", "currency", "status", "created_at")
    list_filter = ("method", "status", "channel")
