import os

from locust import HttpUser, between, task

SHARE_PATH = os.getenv("LOCUST_SHARE_PATH", "")


class Visitor(HttpUser):
    """A pretend visitor who browses Foilbeat's public pages."""

    wait_time = between(1, 4)

    @task(5)
    def home(self):
        self.client.get("/")

    @task(3)
    def shared_watchlist(self):
        if SHARE_PATH:
            self.client.get(SHARE_PATH, name="/share/https://foilbeat.com/share/L5iPY-zgi-JpfEYkUW_A6Q")

    @task(1)
    def privacy(self):
        self.client.get("/privacy")

    @task(1)
    def terms(self):
        self.client.get("/terms")

    @task(2)
    def stylesheet(self):
        self.client.get("/static/style.css")