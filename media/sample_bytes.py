import json

from hall_http import Problem


def encode_sample_bytes(samples):
    if not isinstance(samples, list) or any(type(sample) is not int for sample in samples):
        raise Problem(400, 'invalid_samples', 'Samples must be an array of integers')
    return json.dumps(samples, separators=(',', ':')).encode('utf-8')
