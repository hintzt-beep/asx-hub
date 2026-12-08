import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import fake_store; sys.modules["store"] = fake_store
sys.path.insert(0, os.getcwd())
exec(compile(open("dashboard.py").read(), "dashboard.py", "exec"), {"__name__": "__main__"})
