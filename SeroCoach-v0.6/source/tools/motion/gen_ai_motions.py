"""AI-generated 3D motions (MoMask text-to-motion, MIT code; weights trained on HumanML3D = research-only data -> every clip is
marked source 'ai' so it can be replaced with a licensed one before release).

    python gen_ai_motions.py            # every motion in MOTIONS not generated yet
    python gen_ai_motions.py tennis_serve "a person serves a tennis ball"   # one extra

Output: models/motion/out/<id>.npy (frames x 22 joints x 3, metres, y-up, 20 fps, foot-IK cleaned) + out/index.json"""
import json, os, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MOMASK = os.path.join(PKG, 'models', 'motion', 'momask')
OUT = os.path.join(PKG, 'models', 'motion', 'out')

MOTIONS = {
    # everyday
    'walk': 'a person walks forward casually', 'walk_slow': 'a person walks forward slowly and relaxed', 'jog': 'a person jogs forward',
    'run': 'a person runs forward fast', 'walk_back': 'a person walks backwards', 'sidestep': 'a person steps sideways to the left and back',
    'turn_around': 'a person turns around in place', 'sit_down': 'a person sits down on a chair', 'stand_up': 'a person stands up from a chair',
    'sit_idle': 'a person sits on a chair and relaxes', 'lie_down': 'a person lies down on the floor', 'get_up': 'a person gets up from the floor',
    'pick_up': 'a person bends down and picks something up from the floor', 'put_down': 'a person puts an object down on a table',
    'carry_box': 'a person carries a heavy box with both hands while walking', 'drink': 'a person drinks from a cup with the right hand',
    'eat': 'a person eats food with the right hand', 'phone_call': 'a person holds a phone to the ear and talks', 'wave_hello': 'a person waves hello with the right hand',
    'wave_bye': 'a person waves goodbye with both hands', 'clap': 'a person claps hands', 'point': 'a person points forward with the right hand',
    'stretch_arms': 'a person stretches both arms up', 'yawn': 'a person yawns and stretches', 'scratch_head': 'a person scratches the head',
    'shrug': 'a person shrugs the shoulders', 'check_watch': 'a person looks at the watch on the left wrist', 'look_around': 'a person looks around curiously',
    'bow': 'a person bows', 'salute': 'a person salutes with the right hand', 'cross_arms': 'a person crosses the arms', 'hands_hips': 'a person puts hands on the hips',
    'open_door': 'a person opens a door and walks through', 'stairs_up': 'a person walks up stairs', 'stairs_down': 'a person walks down stairs',
    'climb_ladder': 'a person climbs a ladder', 'push_cart': 'a person pushes a cart forward', 'pull_rope': 'a person pulls a rope with both hands',
    'think': 'a person stands and thinks with a hand on the chin', 'celebrate': 'a person raises both arms and celebrates', 'cheer': 'a person cheers and jumps with joy',
    'laugh': 'a person laughs and holds the belly', 'sad': 'a person walks sadly with the head down', 'angry_stomp': 'a person stomps angrily',
    'tiptoe': 'a person sneaks forward on tiptoes', 'march': 'a person marches in place', 'skip': 'a person skips forward happily', 'limp': 'a person limps forward',
    'crawl': 'a person crawls on hands and knees', 'kneel': 'a person kneels down on one knee', 'balance': 'a person balances on one foot with arms out',
    # exercise
    'jump_in_place': 'a person jumps up and down in place', 'jump_forward': 'a person jumps forward', 'hop_one_leg': 'a person hops on the left leg',
    'jumping_jacks': 'a person does jumping jacks', 'squats': 'a person does squats', 'lunges': 'a person does forward lunges', 'pushups': 'a person does push-ups',
    'situps': 'a person does sit-ups on the floor', 'plank': 'a person holds a plank on the floor', 'burpees': 'a person does burpees',
    'stretch_legs': 'a person stretches the legs and touches the toes', 'yoga_tree': 'a person does the yoga tree pose', 'yoga_warrior': 'a person does the yoga warrior pose',
    'tai_chi': 'a person does slow tai chi movements', 'meditate': 'a person sits cross-legged and meditates', 'jump_rope': 'a person skips rope',
    'hula_hoop': 'a person spins a hula hoop around the waist', 'bicep_curl': 'a person lifts dumbbells with both arms', 'shoulder_press': 'a person presses weights above the head',
    'deadlift': 'a person lifts a heavy barbell from the floor', 'handstand': 'a person does a handstand', 'cartwheel': 'a person does a cartwheel',
    # sports
    'throw_ball': 'a person throws a ball with the right hand', 'catch_ball': 'a person catches a ball with both hands', 'dribble': 'a person dribbles a basketball',
    'shoot_basket': 'a person jumps and shoots a basketball', 'kick_ball': 'a person kicks a soccer ball with the right foot', 'tennis_forehand': 'a person swings a tennis forehand',
    'tennis_serve': 'a person serves a tennis ball', 'golf_swing': 'a person swings a golf club', 'baseball_swing': 'a person swings a baseball bat',
    'bowling': 'a person bowls a bowling ball', 'volleyball_spike': 'a person jumps and spikes a volleyball', 'boxing': 'a person throws boxing punches',
    'kick_karate': 'a person does a karate kick', 'fencing': 'a person lunges forward with a fencing sword', 'archery': 'a person draws a bow and shoots an arrow',
    'swim': 'a person makes swimming strokes with the arms', 'ski': 'a person skis down a slope', 'surf': 'a person balances on a surfboard',
    'skateboard': 'a person rides a skateboard', 'row_boat': 'a person rows a boat', 'fishing': 'a person casts a fishing rod', 'climb_wall': 'a person climbs a wall',
    # dance
    'dance_hiphop': 'a person dances hip hop', 'dance_salsa': 'a person dances salsa', 'dance_waltz': 'a person dances a waltz', 'dance_ballet': 'a person does a ballet spin',
    'dance_disco': 'a person dances disco pointing up and down', 'dance_robot': 'a person does the robot dance',
    # chores / hobbies
    'sweep': 'a person sweeps the floor with a broom', 'mop': 'a person mops the floor', 'wash_dishes': 'a person washes dishes at a sink', 'cook_stir': 'a person stirs a pot while cooking',
    'chop': 'a person chops vegetables', 'type_keyboard': 'a person types on a keyboard', 'write_board': 'a person writes on a board', 'read_book': 'a person reads a book',
    'take_photo': 'a person takes a photo with a camera', 'play_guitar': 'a person plays the guitar', 'play_drums': 'a person plays the drums', 'play_violin': 'a person plays the violin',
    'garden_dig': 'a person digs with a shovel', 'paint_wall': 'a person paints a wall with a roller',
    # figures / poses
    'hero_pose': 'a person stands proudly with fists on the hips', 'flex': 'a person flexes the arm muscles', 'victory_pose': 'a person raises a fist in victory',
    'thinker_pose': 'a person sits and rests the chin on the hand', 'karate_stance': 'a person takes a fighting stance', 'selfie': 'a person holds up a phone and poses for a selfie',
}


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def load_models():
    import scipy.linalg  # noqa: F401  (import numpy's dependants before adding the aliases below)
    for k, v in (('float', float), ('int', int), ('object', object)):   # MoMask predates numpy 2 (np.bool exists again in 2.x)
        if k not in np.__dict__:
            setattr(np, k, v)
    os.chdir(MOMASK); sys.path.insert(0, MOMASK)
    sys.argv = ['gen', '--gpu_id', '0', '--ext', 'sero', '--text_prompt', 'x']
    import torch
    import gen_t2m as G
    from options.eval_option import EvalT2MOptions
    from utils.get_opt import get_opt
    from os.path import join as pj
    opt = EvalT2MOptions().parse(); opt.device = torch.device('cuda:0')
    root = pj(opt.checkpoints_dir, opt.dataset_name, opt.name); mopt = get_opt(pj(root, 'opt.txt'), device=opt.device)
    vopt = get_opt(pj(opt.checkpoints_dir, opt.dataset_name, mopt.vq_name, 'opt.txt'), device=opt.device); vopt.dim_pose = 263
    vq, vopt = G.load_vq_model(vopt)
    mopt.num_tokens = vopt.nb_code; mopt.num_quantizers = vopt.num_quantizers; mopt.code_dim = vopt.code_dim
    ropt = get_opt(pj(opt.checkpoints_dir, opt.dataset_name, opt.res_name, 'opt.txt'), device=opt.device)
    res = G.load_res_model(ropt, vopt, opt); t2m = G.load_trans_model(mopt, opt, 'latest.tar'); le = G.load_len_estimator(mopt)
    for m in (t2m, vq, res, le):
        m.eval(); m.to(opt.device)
    meta = pj(opt.checkpoints_dir, opt.dataset_name, mopt.vq_name, 'meta')
    mean, std = np.load(pj(meta, 'mean.npy')), np.load(pj(meta, 'std.npy'))
    return dict(opt=opt, t2m=t2m, vq=vq, res=res, le=le, mean=mean, std=std, torch=torch)


def generate(M, text, seed=10107):
    torch = M['torch']; import torch.nn.functional as Fn
    from torch.distributions.categorical import Categorical
    from utils.motion_process import recover_from_ric
    from utils.fixseed import fixseed
    from visualization.joints2bvh import Joint2BVHConvertor
    fixseed(seed); opt = M['opt']
    with torch.no_grad():
        emb = M['t2m'].encode_text([text]); lens = Categorical(Fn.softmax(M['le'](emb), -1)).sample()
        lens = torch.clamp(lens, min=12, max=49)            # 2.4 .. 9.8 s
        ids = M['t2m'].generate([text], lens, timesteps=opt.time_steps, cond_scale=opt.cond_scale, temperature=opt.temperature, topk_filter_thres=opt.topkr, gsample=opt.gumbel_sample)
        ids = M['res'].generate(ids, [text], lens, temperature=1, cond_scale=5)
        mot = M['vq'].forward_decoder(ids).detach().cpu().numpy()[0] * M['std'] + M['mean']
    n = int(lens[0]) * 4; joints = recover_from_ric(torch.from_numpy(mot[:n]).float(), 22).numpy()
    tmp = os.path.join(OUT, '_tmp.bvh'); _, ik = Joint2BVHConvertor().convert(joints, filename=tmp, iterations=100)   # foot IK: no skating
    return np.asarray(ik, np.float32)


if __name__ == '__main__':
    import warnings; warnings.filterwarnings('ignore')
    os.makedirs(OUT, exist_ok=True); ip = os.path.join(OUT, 'index.json')
    index = json.load(open(ip)) if os.path.exists(ip) else {}
    todo = {sys.argv[1]: sys.argv[2]} if len(sys.argv) > 2 else {k: v for k, v in MOTIONS.items() if k not in index}
    M = load_models(); log('MoMask loaded,', len(todo), 'motions to make')
    for mid, text in todo.items():
        t = time.time()
        try:
            j = generate(M, text); np.save(os.path.join(OUT, mid + '.npy'), j)
            index[mid] = {'text': text, 'frames': int(len(j)), 'fps': 20, 'source': 'ai', 'model': 'MoMask (HumanML3D, research-only data)'}
            json.dump(index, open(ip, 'w'), indent=1); log(mid, len(j), 'frames', '%.1fs' % (time.time() - t))
        except Exception as e:
            log('FAILED', mid, repr(e)[:200])
