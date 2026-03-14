import numpy as np

RI_TABLE = {
    1: 0.0,
    2: 0.0,
    3: 0.58,
    4: 0.90,
    5: 1.12,
    6: 1.24,
    7: 1.32,
    8: 1.41,
    9: 1.45,
    10: 1.49
}


def build_reciprocal_matrix(size, comparisons):
    """
    Tạo ma trận đối xứng nghịch đảo từ danh sách so sánh cặp

    size: số phần tử
    comparisons: list tuple (i, j, value) với i < j, index bắt đầu từ 0

    Ví dụ:
    [
        (0, 1, 2),
        (0, 2, 3),
        (1, 2, 4)
    ]
    """
    matrix = np.ones((size, size), dtype=float)

    for i, j, value in comparisons:
        matrix[i][j] = value
        matrix[j][i] = 1.0 / value

    return matrix


def ahp_weights(matrix):
    """
    Tính trọng số AHP bằng phương pháp eigenvector

    return:
        weights: vector trọng số
        lambda_max: trị riêng lớn nhất
        ci: chỉ số nhất quán
        cr: tỷ lệ nhất quán
    """
    matrix = np.array(matrix, dtype=float)
    n = matrix.shape[0]

    eigenvalues, eigenvectors = np.linalg.eig(matrix)
    max_index = np.argmax(eigenvalues.real)

    lambda_max = float(eigenvalues[max_index].real)

    weights = eigenvectors[:, max_index].real
    weights = np.abs(weights)
    weights = weights / weights.sum()

    if n > 1:
        ci = (lambda_max - n) / (n - 1)
    else:
        ci = 0.0

    ri = RI_TABLE.get(n, 1.49)
    cr = ci / ri if ri != 0 else 0.0

    return weights, lambda_max, ci, cr


def synthesize(criteria_weights, alternative_weights_by_criteria):
    """
    Tổng hợp điểm cuối cùng cho các phương án

    criteria_weights: vector trọng số tiêu chí, length n
    alternative_weights_by_criteria:
        list gồm n vector,
        mỗi vector là trọng số phương án theo 1 tiêu chí, length m

    return:
        final_scores: vector điểm cuối cùng của m phương án
    """
    W = np.array(alternative_weights_by_criteria).T  # m x n
    final_scores = W.dot(np.array(criteria_weights))
    return final_scores


def safe_float(value, default=1.0):
    try:
        if isinstance(value, str) and "/" in value:
            a, b = value.split("/")
            return float(a) / float(b)
        return float(value)
    except (ValueError, TypeError, ZeroDivisionError):
        return default