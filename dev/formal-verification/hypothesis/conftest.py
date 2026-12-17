from hypothesis import settings

settings.register_profile("demo", deadline=None, max_examples=500)
settings.load_profile("demo")
