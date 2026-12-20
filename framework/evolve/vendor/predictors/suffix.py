from . import Predictor


def predict(tokens, width):
    for k in range(min(12, len(tokens) - 1), 0, -1):
        suffix = tokens[-k:]
        for i in range(len(tokens) - k - 1, -1, -1):
            if tokens[i : i + k] == suffix:
                return tokens[i + k : i + k + width]
    return ()


predictor = Predictor(predict)
