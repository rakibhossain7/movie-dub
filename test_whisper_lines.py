from whisper_lines import clean

def seg(start, end, text):
    return {"start": start, "end": end, "text": text}

got = clean([seg(0, 1, "Hi."), seg(1, 2, "This way."), seg(2, 3, "this way"), seg(3, 3, "empty"),
             seg(4, 5, "..."), seg(9, 12, "Bye"), seg(10, 11, "late")], 10)
assert [(l["english"], l["end"]) for l in got] == [("Hi.", 1), ("This way.", 2), ("Bye", 10)], got
print("ok")
