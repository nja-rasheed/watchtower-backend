import redis
from dotenv import load_dotenv
import os


load_dotenv()

REDIS_URL = os.getenv("REDIS_URL")
if not REDIS_URL:
  raise ValueError("REDIS_URL is not set in your .env file")

redis_client = redis.from_url(REDIS_URL, decode_responses=True)



