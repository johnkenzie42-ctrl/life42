import os

timeout = 120
workers = 2
bind = "0.0.0.0:" + os.environ.get("PORT", "10000")
