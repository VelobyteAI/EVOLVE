import Chessy.Terms

theorem corner_first (c : Cell 64) (h : c.at_ = 0) : Corner c := .inl h
