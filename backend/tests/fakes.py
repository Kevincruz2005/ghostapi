"""A stand-in for the language model that gives prepared answers."""

from ghostapi.llm import Usage


class FakeModel:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []
        self.usage = Usage()

    def ask(self, shape, messages, effort="medium", temperature=0.0):
        self.asked.append(messages)
        answer = self.answers.pop(0)
        return answer(shape, messages) if callable(answer) else shape.model_validate(answer)
