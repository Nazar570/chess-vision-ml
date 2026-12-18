import os
import cv2
import glob


def fen_to_squares(fen_filename):
    board_part = fen_filename.replace("-", "/")
    squares = []
    for char in board_part:
        if char == "/":
            continue
        if char.isdigit():
            squares.extend(["empty"] * int(char))
        else:
            squares.append(char)
    return squares


def create_dataset(source_dir, dest_dir, num_boards=1000):
    classes = ["P", "N", "B", "R", "Q", "K", "p", "n", "b", "r", "q", "k", "empty"]
    for split in ["train", "val"]:
        for c in classes:
            os.makedirs(os.path.join(dest_dir, split, c), exist_ok=True)

    train_dir = os.path.join(source_dir, "train")
    if not os.path.exists(train_dir):
        train_dir = os.path.join(source_dir, "dataset", "train")

    image_files = glob.glob(os.path.join(train_dir, "*.jpeg"))

    if not image_files:
        print(f"Error: No .jpeg files found in {train_dir}")
        return

    print(f"Found {len(image_files)} images. Starting processing...")
    processed = 0

    for img_path in image_files:
        if processed >= num_boards:
            break

        filename = os.path.basename(img_path)
        fen_string = os.path.splitext(filename)[0]

        img = cv2.imread(img_path)
        if img is None:
            continue

        img = cv2.resize(img, (400, 400))
        square_size = 50

        squares_labels = fen_to_squares(fen_string)

        if len(squares_labels) != 64:
            continue

        split = "train" if processed < (num_boards * 0.8) else "val"

        idx = 0
        for rank in range(8):
            for file in range(8):
                label = squares_labels[idx]

                y_start, y_end = rank * square_size, (rank + 1) * square_size
                x_start, x_end = file * square_size, (file + 1) * square_size
                square_img = img[y_start:y_end, x_start:x_end]

                save_path = os.path.join(dest_dir, split, label, f"board{processed}_sq{idx}.jpg")
                cv2.imwrite(save_path, square_img)
                idx += 1

        processed += 1
        if processed % 100 == 0:
            print(f"Processed {processed}/{num_boards} boards...")


if __name__ == "__main__":
    create_dataset("./data/chess-positions", "./data/squares_dataset", num_boards=1000)
    print("Dataset generation complete!")
