import Boards

def Corner (c : Cell 64) : Prop := c.at_ = 0 ∨ c.at_ = 63
