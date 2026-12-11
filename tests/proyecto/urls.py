from django.contrib import admin
from django.contrib.auth.views import LoginView
from django.http import HttpResponse
from django.urls import path


def inicio(request):
    return HttpResponse(f"hola {request.user.get_username()}")


urlpatterns = [
    path("admin/", admin.site.urls),
    path("ingresar/", LoginView.as_view(template_name="ingresar.html"), name="ingresar"),
    path("", inicio, name="inicio"),
]
