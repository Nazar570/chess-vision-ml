def build_fen_from_predictions(preds_list):
    fen_rows = []

    for i in range(0, 64, 8):
        row = preds_list[i:i+8]
        row_str = ""
        empty_count = 0

        for piece in row:
            if piece == "empty":
                empty_count += 1
            else:
                if empty_count > 0:
                    row_str += str(empty_count)
                    empty_count = 0
                row_str += piece

        if empty_count > 0:
            row_str += str(empty_count)

        fen_rows.append(row_str)

    return "/".join(fen_rows) + " w - - 0 1"


def basic_piece_sanity(predicted_labels):
    return predicted_labels.count("K") == 1 and predicted_labels.count("k") == 1
