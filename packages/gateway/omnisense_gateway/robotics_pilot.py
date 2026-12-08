"""Local, observation-only gateway for simulation teams."""

from fastapi import FastAPI

from omnisense_gateway.app import create_app
from omnisense_gateway.state import GatewayState


def create_pilot() -> FastAPI:
    return create_app(GatewayState(application_profile="physical-ai"))
