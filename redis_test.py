import redis

r = redis.Redis(host="localhost", port=6379)
r.set("healthcheck", "ok")
print(r.get("healthcheck"))
