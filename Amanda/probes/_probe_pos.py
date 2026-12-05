import sys
sys.path.insert(0, '/home/tohter/LipidQwen/Amanda')
from teachers.train_text import TextTeacher
t = TextTeacher.__new__(TextTeacher)
for sent in ["он поддерживает уровень кислорода", "вера запускает изменения", "кошка сожрала канарейку"]:
    print("SENT:", sent)
    for x in t._tokens_with_morph(sent):
        print("   ", x['lemma'], x['pos'], x['case'])
