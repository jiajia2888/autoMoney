"""Approved expressive voice instructions, shared by preview and production."""
def instruction_for(text, override=''):
    if override.strip():return override.strip()
    if text.startswith('投流'):return '请用略快的语速，自然地反问。'
    if text.startswith('这话'):return '请用略快的语速，略带感慨地说。'
    if text.startswith('很多达人'):return '请用略快的语速，自然地表达疑问。'
    if text.startswith('今天'):return '请用略快的语速，自信亲切地说。'
    if text.startswith('先记住') or any(x in text for x in ('最关键','重点','记住')):return '请用略快的语速，认真强调重点。'
    if text.startswith('它会放大'):return '请用略快的语速，自然地讲解。'
    if text.endswith(('？','?')):return '请用略快的语速，自然地表达疑问。'
    return '请用略快的语速，自信自然地说。'
