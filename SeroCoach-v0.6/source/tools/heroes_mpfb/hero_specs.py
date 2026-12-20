"""The five heroes as MakeHuman / MPFB recipes: macro shape (0..1 sliders), optional face detail targets, free CC0 / CC-BY assets.
Natural adult proportions (lifelike), athletic builds; suits are recoloured per hero in the app (garment shader)."""

def race(asian=0.0, caucasian=0.0, african=0.0):
    t = asian + caucasian + african
    return {'asian': asian / t, 'caucasian': caucasian / t, 'african': african / t}


def macro(gender, age=0.5, muscle=0.5, weight=0.5, height=0.5, proportions=0.9, cupsize=0.5, firmness=0.6, **r):
    return {'gender': gender, 'age': age, 'muscle': muscle, 'weight': weight, 'proportions': proportions, 'height': height,
            'cupsize': cupsize, 'firmness': firmness, 'race': race(**r)}


HEROES = {
    'titan': {'macro': macro(1.0, age=0.52, muscle=1.0, weight=0.62, height=0.6, proportions=1.0, caucasian=1.0),
              'skin': 'Toigo light skin male ginger', 'hair': 'Short02', 'brows': 'Eyebrow001',
              'eyes': 'bluegreen', 'clothes': ['Male casualsuit06', 'Shoes06']},
    'granite': {'macro': macro(1.0, age=0.6, muscle=0.92, weight=0.72, height=0.55, proportions=0.95, african=0.85, caucasian=0.15),
                'skin': 'Mindfront skin male african middleage', 'hair': 'Short01', 'brows': 'Eyebrow002',
                'eyes': 'brownlight', 'clothes': ['Male worksuit01', 'Shoes02']},
    'vex': {'macro': macro(0.0, age=0.46, muscle=0.75, weight=0.42, height=0.58, proportions=1.0, cupsize=0.45, asian=0.6, caucasian=0.4),
            'skin': 'Onlytheghosts young eurasian female', 'hair': 'Toigo blunt bob', 'brows': 'Eyebrow010',
            'eyes': 'brown', 'clothes': ['Female sportsuit01', 'Shoes03']},
    'ember': {'macro': macro(0.0, age=0.48, muscle=0.7, weight=0.48, height=0.56, proportions=1.0, cupsize=0.5, caucasian=1.0),
              'skin': 'Toigo light skin female ginger', 'hair': 'Long01', 'brows': 'Eyebrow011',
              'eyes': 'green', 'clothes': ['Female sportsuit01', 'Shoes03']},
    'rime': {'macro': macro(0.0, age=0.5, muscle=0.6, weight=0.44, height=0.64, proportions=1.0, cupsize=0.5, caucasian=1.0),
             'skin': 'Toigo light skin female freckles', 'hair': 'Elvs french braid variation', 'brows': 'Eyebrow009',
             'eyes': 'ice', 'clothes': ['Female sportsuit01', 'Shoes03']},
}
