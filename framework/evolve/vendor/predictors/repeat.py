from . import Predictor


def predict(tokens, width):
    return (tokens[-1],) * width


predictor = Predictor(predict)
