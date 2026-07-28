import pytest
from django.contrib.staticfiles import finders
from django.urls import reverse


@pytest.mark.django_db
def test_home_is_available(client):
    response = client.get(reverse("core:home"))

    assert response.status_code == 200
    assert "ALMA" in response.content.decode()
    assert "Abrir instrucciones de uso" in response.content.decode()


def test_guided_experience_assets_are_available():
    assert finders.find("css/alma.css")
    assert finders.find("js/alma.js")


@pytest.mark.django_db
def test_health_endpoint_reports_version(client):
    response = client.get(reverse("core:health"))

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "alma",
        "version": "0.7.0",
    }
