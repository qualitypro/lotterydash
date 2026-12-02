"""Sprint 05D: conservative Pick 3 playslip generation, no printer I/O."""

def generate_full_slip(rng):
    """Return exactly five valid panel selections; QP may be chosen, VOID never."""
    result=[]
    for _ in range(5):
        mode='qp' if rng.randrange(4)==0 else 'manual'
        digits=''.join(str(rng.randrange(10)) for _ in range(3))
        # Box and Straight/Box require at least two distinct digits.
        allowed=['straight','front_pair','back_pair']
        if len(set(digits)) >= 2:
            allowed.extend(['box','straight_box'])
        play_type=rng.choice(allowed)
        # Straight/Box requires a $1 selection.
        amount='1.00' if play_type=='straight_box' else rng.choice(['0.50','1.00'])
        result.append({'mode':mode, 'digits':digits if mode=='manual' else '',
                       'play_type':play_type, 'amount':amount,
                       'draw':rng.choice(['midday','evening','both'])})
    return result
