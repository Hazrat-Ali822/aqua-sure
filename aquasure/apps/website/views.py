from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from django.views.generic import ListView, TemplateView

from apps.core.http import client_ip
from apps.core.periods import PeriodForm, period_context
from apps.core.ratelimit import hit_rate_limit

from .content import PROCESS_STEPS, PRODUCTS
from .forms import EnquiryForm
from .models import Enquiry

ENQUIRY_SUCCESS_MESSAGE = "Thank you. Our team will contact you shortly."
TOO_MANY_REQUESTS = 429


class HomeView(TemplateView):
    template_name = "website/home.html"
    extra_context = {"products": PRODUCTS, "process_steps": PROCESS_STEPS[:4], "nav": "home"}


class ProductsView(TemplateView):
    template_name = "website/products.html"
    extra_context = {"products": PRODUCTS, "nav": "products"}


class ProcessView(TemplateView):
    template_name = "website/process.html"
    extra_context = {"process_steps": PROCESS_STEPS, "nav": "process"}


class DeliveryView(TemplateView):
    template_name = "website/delivery.html"
    extra_context = {"nav": "delivery"}


@require_http_methods(["GET", "POST"])
def contact(request):
    """Contact page with the enquiry form (CSRF-protected, honeypot, per-IP rate limit)."""
    status = 200
    if request.method == "POST":
        form = EnquiryForm(request.POST)
        limited = hit_rate_limit(
            "enquiry",
            client_ip(request),
            limit=settings.ENQUIRY_RATE_LIMIT,
            window_seconds=settings.ENQUIRY_RATE_WINDOW_SECONDS,
        )
        if limited:
            form.add_error(None, "Too many enquiries from your connection. Please try again later.")
            status = TOO_MANY_REQUESTS
        elif form.is_spam():
            # Respond exactly as for a real enquiry so bots learn nothing; store nothing.
            messages.success(request, ENQUIRY_SUCCESS_MESSAGE)
            return redirect(reverse("website:contact") + "#enquiry")
        elif form.is_valid():
            form.save()
            messages.success(request, ENQUIRY_SUCCESS_MESSAGE)
            return redirect(reverse("website:contact") + "#enquiry")
        else:
            status = 400
    else:
        requested_type = request.GET.get("type", "")
        initial_type = requested_type if requested_type in Enquiry.Type.values else Enquiry.Type.HOME
        form = EnquiryForm(initial={"enquiry_type": initial_type})
    return render(request, "website/contact.html", {"form": form, "nav": "contact"}, status=status)


class EnquiryListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """Staff list of website enquiries inside the ERP."""

    permission_required = "website.view_enquiry"
    template_name = "website/staff/enquiry_list.html"
    context_object_name = "enquiries"
    paginate_by = 50

    def selected_status(self) -> str:
        status = self.request.GET.get("status", "")
        return status if status in Enquiry.Status.values else ""

    def get_queryset(self):
        queryset = Enquiry.objects.all()
        status = self.selected_status()
        start, end = PeriodForm(self.request.GET).dates()
        if start:
            queryset = queryset.filter(created_at__date__gte=start)
        if end:
            queryset = queryset.filter(created_at__date__lte=end)
        return queryset.filter(status=status) if status else queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["statuses"] = Enquiry.Status.choices
        context["selected_status"] = self.selected_status()
        context.update(period_context(self.request.GET))
        params = self.request.GET.copy()
        params.pop("page", None)
        context["filter_query"] = params.urlencode()
        return context
