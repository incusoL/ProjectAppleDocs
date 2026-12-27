"""Read local account identifiers only."""
import os

UUID = os.getenv('APPLE_UUID', '')
PROFILE = os.getenv('APPLE_PROFILE_ID', '')
USERNAME = os.getenv('APPLE_USERNAME', '')
