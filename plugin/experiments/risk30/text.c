/* Synthetic desktop tick 1 only. Read matched full-resolution luma planes
 * from the test pipe. Report text-region PSNR and horizontal edge contrast.
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

enum { WIDTH = 1920, HEIGHT = 1080, PIXELS = WIDTH * HEIGHT };
static uint8_t input[PIXELS], output[PIXELS];

int main(void)
{
    if (fread(input, 1, PIXELS, stdin) != PIXELS ||
        fread(output, 1, PIXELS, stdin) != PIXELS || getchar() != EOF)
        return 2;
    double error = 0, contrast = 0, kept = 0;
    unsigned int count = 0, edges = 0;
    for (int i = 0; i < 7; ++i) {
        int left = 145 + (i % 4) * 413 + 18;
        int top = 78 + (i / 4) * 477 + 75;
        for (int y = top; y < top + 349; ++y) {
            for (int x = left; x < left + 355; ++x) {
                int k = y * WIDTH + x;
                int delta = input[k] - output[k];
                error += delta * delta;
                count++;
                int dx = input[k] - input[k - 1];
                if (x == left || abs(dx) < 32)
                    continue;
                int dy = output[k] - output[k - 1];
                contrast += abs(dx);
                kept += dx > 0 ? dy : -dy;
                edges++;
            }
        }
    }
    if (!edges || !count)
        return 3;
    printf("[%.4f,%.6f,%u]\n", error ? 10 * log10(65025.0 * count / error) : 99.0,
           kept / contrast, edges);
    return 0;
}
