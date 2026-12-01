from django.urls import path

from . import views

app_name = "accounting"

urlpatterns = [
    path("accounts/", views.AccountListView.as_view(), name="account_list"),
    path("accounts/add/", views.AccountCreateView.as_view(), name="account_create"),
    path("accounts/<int:pk>/edit/", views.AccountUpdateView.as_view(), name="account_update"),
    path("posting-rules/", views.PostingRuleListView.as_view(), name="posting_rules"),
    path("journals/", views.JournalListView.as_view(), name="journal_list"),
    path("journals/add/", views.ManualJournalCreateView.as_view(), name="journal_create"),
    path("journals/<int:pk>/", views.JournalDetailView.as_view(), name="journal_detail"),
    path("journals/<int:pk>/reverse/", views.JournalReverseView.as_view(), name="journal_reverse"),
    path("periods/", views.PeriodListView.as_view(), name="period_list"),
    path("periods/<int:pk>/", views.PeriodDetailView.as_view(), name="period_detail"),
    path("periods/<int:pk>/close/", views.PeriodCloseView.as_view(), name="period_close"),
    path("periods/<int:pk>/reopen/", views.PeriodReopenView.as_view(), name="period_reopen"),
    path("trial-balance/", views.TrialBalanceView.as_view(), name="trial_balance"),
    path("profit-and-loss/", views.ProfitLossView.as_view(), name="profit_loss"),
    path("balance-sheet/", views.BalanceSheetView.as_view(), name="balance_sheet"),
    path("ledger/", views.LedgerView.as_view(), name="ledger"),
    path("reconciliation/", views.ReconciliationView.as_view(), name="reconciliation"),
]
