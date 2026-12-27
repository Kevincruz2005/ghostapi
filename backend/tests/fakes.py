"""A stand-in for the language model that gives prepared answers."""

from ghostapi.llm import Asks, Usage


class FakeModel(Asks):
    def __init__(self, *answers):
        self.prepared = list(answers)
        self.asked = []
        self.usage = Usage()

    def answers(self, shape, messages, effort, temperature, count):
        return [self._next(shape, messages) for _ in range(count)]

    def _next(self, shape, messages):
        self.asked.append(messages)
        answer = self.prepared.pop(0)
        return answer(shape, messages) if callable(answer) else shape.model_validate(answer)
