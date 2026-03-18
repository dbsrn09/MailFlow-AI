from django.contrib import admin

from .models import ApiQuota, EmailAnalysis, EmailMessage, FinalStateSummary, GmailSyncState, GoogleCredential, LLMCache, Subscription, UsageLog, UserProfile


@admin.register(EmailMessage)
class EmailMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "provider", "provider_message_id", "subject", "sent_at", "created_at")
    search_fields = ("provider_message_id", "subject", "from_email")
    list_filter = ("provider", "created_at")


@admin.register(EmailAnalysis)
class EmailAnalysisAdmin(admin.ModelAdmin):
    list_display = ("id", "message_id", "industry", "intent", "confidence", "status", "created_at")
    search_fields = ("industry", "intent")
    list_filter = ("industry", "intent", "status", "created_at")


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("id", "user_key", "plan", "is_active", "current_period_start", "current_period_end", "created_at")
    search_fields = ("user_key",)
    list_filter = ("plan", "is_active")


@admin.register(ApiQuota)
class ApiQuotaAdmin(admin.ModelAdmin):
    list_display = ("id", "plan", "monthly_email_limit", "monthly_llm_token_limit", "created_at")
    list_filter = ("plan",)


@admin.register(UsageLog)
class UsageLogAdmin(admin.ModelAdmin):
    list_display = ("id", "user_key", "event_type", "model_tier", "tokens_in", "tokens_out", "created_at")
    search_fields = ("user_key", "event_type")
    list_filter = ("model_tier", "event_type", "created_at")


@admin.register(FinalStateSummary)
class FinalStateSummaryAdmin(admin.ModelAdmin):
    list_display = ("id", "user_key", "entity_type", "entity_key", "updated_at")
    search_fields = ("user_key", "entity_type", "entity_key")
    list_filter = ("entity_type",)


@admin.register(LLMCache)
class LLMCacheAdmin(admin.ModelAdmin):
    list_display = ("id", "cache_key", "created_at", "expires_at")
    search_fields = ("cache_key",)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("id", "user_id", "business_domain", "created_at", "updated_at")
    search_fields = ("user__username", "user__email", "business_domain")
    list_filter = ("business_domain",)


@admin.register(GoogleCredential)
class GoogleCredentialAdmin(admin.ModelAdmin):
    list_display = ("id", "user_id", "google_email", "created_at", "updated_at")
    search_fields = ("google_email", "user__username", "user__email")


@admin.register(GmailSyncState)
class GmailSyncStateAdmin(admin.ModelAdmin):
    list_display = ("id", "google_email", "last_history_id", "updated_at")
    search_fields = ("google_email",)

