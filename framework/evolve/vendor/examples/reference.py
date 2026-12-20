from . import Example


def bind(factory, options):
    return factory.recurrence(options)


program = Example(bind, default=True, cpu_only=True, capacity=16, context=4096)
