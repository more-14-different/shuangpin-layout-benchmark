// Exact RTX 4060 CUDA QAP relabeling scorer for 21x26 toned CKT v5.2.
//
// Given a fixed 21x26 layout's resolved (len, rank) rows from samecol_2126_fast_cpu.cpp,
// builds exact unary tables u_char[230], u_w3[230], u_w2_diag[230] and symmetrized
// quadratic table q_w2_sym[230 * 230] over all 230 within-row (slot -> new_key) assignments
// (10*10 + 9*9 + 7*7 = 230 states).
//
// Then scores arbitrary batches of 26-slot within-row permutations in parallel on CUDA,
// returning exact 4-track CKT v5.2 (default & doubled cognitive cost) for each permutation
// assuming fixed self-collision resolutions (followed by exact C++ full-competition audit
// on Top-K candidates to capture any cross-length word2<->word3/word4 shifts).

#include <cuda_runtime.h>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <vector>

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif

static constexpr int N_SLOTS = 26;
static constexpr int N_STATES = 230; // 10*10 + 9*9 + 7*7
static constexpr double ERR_RECOVERY_MS = 782.2;

// Physical key indices (A=0 .. Z=25) in canonical slot order:
// Row 0 (0..9):   Q(16), W(22), E(4), R(17), T(19), Y(24), U(20), I(8), O(14), P(15)
// Row 1 (10..18): A(0), S(18), D(3), F(5), G(6), H(7), J(9), K(10), L(11)
// Row 2 (19..25): Z(25), X(23), C(2), V(21), B(1), N(13), M(12)
__constant__ int c_region_keys[26] = {
    16, 22, 4, 17, 19, 24, 20, 8, 14, 15,
    0, 18, 3, 5, 6, 7, 9, 10, 11,
    25, 23, 2, 21, 1, 13, 12
};
__constant__ int c_slot_region[26] = {
    0,0,0,0,0,0,0,0,0,0,
    1,1,1,1,1,1,1,1,1,
    2,2,2,2,2,2,2
};
__constant__ int c_reg_start[3] = {0, 10, 19};
__constant__ int c_reg_len[3] = {10, 9, 7};
__constant__ int c_slot_state_base[26] = {
    0, 10, 20, 30, 40, 50, 60, 70, 80, 90,
    100, 109, 118, 127, 136, 145, 154, 163, 172,
    181, 188, 195, 202, 209, 216, 223
};

struct GpuTables {
    float *m_l2, *m_l3i1, *m_l3i2, *m_l4i1, *m_l4i2, *m_l4i3;
    float *e_l2, *e_l3i1, *e_l3i2, *e_l4i1, *e_l4i2, *e_l4i3;
};

struct GpuContext {
    GpuTables t{};
    double ref_v52_motor[4]{};
    double ref_v52_cog[4]{};

    // Row buffers (allocated dynamically)
    uint8_t* d_char_u8 = nullptr; double* d_char_w = nullptr; int char_cap = 0;
    uint8_t* d_w2_u8 = nullptr;   double* d_w2_w = nullptr;   int w2_cap = 0;
    uint8_t* d_w3_u8 = nullptr;   double* d_w3_w = nullptr;   int w3_cap = 0;

    // Bucket CSR for word2 (26*26 = 676 buckets)
    int* d_b_off = nullptr; // 677
    int* d_b_cnt = nullptr; // 676

    // QAP tables
    double* d_u_char = nullptr;    // 230
    double* d_u_w3 = nullptr;      // 230
    double* d_u_w2_diag = nullptr; // 230
    double* d_u_bias = nullptr;    // 230 (optional cross-length overlap bias in CKT units)
    double* d_q_w2 = nullptr;      // 230 * 230
    double* d_q_w2_sym = nullptr;  // 230 * 230

    // Pair task arrays for building q_w2 (max 230*230)
    int* d_pair_s1 = nullptr;
    int* d_pair_s2 = nullptr;

    // Scoring workspace
    uint8_t* d_perms = nullptr; int perm_cap = 0;
    double* d_out = nullptr;    int out_cap = 0; // batch * 2 (cktV52, doubleScore)

    // Current layout constants
    double weights[4]{};
    double cog_tot[4]{};
    double w3_const_motor = 0.0;
    double w4_const_motor = 0.0;
};

static GpuContext* g_gpu = nullptr;

__device__ __forceinline__ double motor_cost_dev(const int* idx, int len, const GpuTables& t) {
    int pair = idx[0] * 30 + idx[1];
    if (len == 2) return (double)t.m_l2[pair];
    if (len == 3) {
        int tri = pair * 30 + idx[2];
        return (double)t.m_l3i1[tri] + (double)t.m_l3i2[tri];
    }
    int first_tri = pair * 30 + idx[2];
    int last_tri = (idx[len - 3] * 30 + idx[len - 2]) * 30 + idx[len - 1];
    double val = (double)t.m_l4i1[first_tri] + (double)t.m_l4i3[last_tri];
    double roll = (double)t.e_l4i1[first_tri] + (double)t.e_l4i3[last_tri];
    for (int s = 0; s < len - 3; ++s) {
        int win = ((idx[s] * 30 + idx[s + 1]) * 30 + idx[s + 2]) * 30 + idx[s + 3];
        val += (double)t.m_l4i2[win];
        roll += (double)t.e_l4i2[win];
    }
    if (len > 4) {
        double e1 = (double)t.e_l4i1[first_tri];
        double e2 = (double)t.e_l4i2[first_tri * 30 + idx[3]];
        double e3 = (double)t.e_l4i3[(idx[1] * 30 + idx[2]) * 30 + idx[3]];
        double tail = (len == 5)
            ? (double)t.e_l2[idx[3] * 30 + idx[4]]
            : (1.0 - (1.0 - (double)t.e_l3i1[last_tri]) * (1.0 - (double)t.e_l3i2[last_tri]));
        val += ERR_RECOVERY_MS * (e1 + e2 + e3 + (1.0 - e1) * (1.0 - e2) * (1.0 - e3) * tail - roll);
    }
    return val;
}

__device__ __forceinline__ void state_to_slot_key(int st, int& slot, int& phys_key) {
    if (st < 100) {
        slot = st / 10;
        phys_key = c_region_keys[st % 10];
    } else if (st < 181) {
        int z = st - 100;
        slot = 10 + z / 9;
        phys_key = c_region_keys[10 + (z % 9)];
    } else {
        int z = st - 181;
        slot = 19 + z / 7;
        phys_key = c_region_keys[19 + (z % 7)];
    }
}

__global__ void build_u_char_kernel(
    const uint8_t* __restrict__ char_u8,
    const double* __restrict__ char_w,
    int n_char,
    GpuTables t,
    double* __restrict__ u_char
) {
    int st = blockIdx.x;
    if (st >= N_STATES) return;
    int target_slot, new_key;
    state_to_slot_key(st, target_slot, new_key);

    double acc = 0.0;
    for (int i = threadIdx.x; i < n_char; i += blockDim.x) {
        const uint8_t* r = char_u8 + (size_t)i * 8;
        if ((int)r[1] == target_slot) {
            int idx[4] = {(int)r[0], new_key, (int)r[2], (int)r[3]};
            acc += char_w[i] * motor_cost_dev(idx, (int)r[4], t);
        }
    }
    __shared__ double smem[256];
    smem[threadIdx.x] = acc;
    __syncthreads();
    for (int s = blockDim.x / 2; s > 0; s >>= 1) {
        if (threadIdx.x < s) smem[threadIdx.x] += smem[threadIdx.x + s];
        __syncthreads();
    }
    if (threadIdx.x == 0) u_char[st] = smem[0];
}

__global__ void build_u_w3_kernel(
    const uint8_t* __restrict__ w3_u8,
    const double* __restrict__ w3_w,
    int n_w3,
    GpuTables t,
    double* __restrict__ u_w3
) {
    int st = blockIdx.x;
    if (st >= N_STATES) return;
    int target_slot, new_key;
    state_to_slot_key(st, target_slot, new_key);

    double acc = 0.0;
    for (int i = threadIdx.x; i < n_w3; i += blockDim.x) {
        const uint8_t* r = w3_u8 + (size_t)i * 8;
        int len = (int)r[6];
        if (len >= 4 && (int)r[3] == target_slot) {
            int idx[6] = {(int)r[0], (int)r[1], (int)r[2], new_key, (int)r[4], (int)r[5]};
            acc += w3_w[i] * motor_cost_dev(idx, len, t);
        }
    }
    __shared__ double smem[256];
    smem[threadIdx.x] = acc;
    __syncthreads();
    for (int s = blockDim.x / 2; s > 0; s >>= 1) {
        if (threadIdx.x < s) smem[threadIdx.x] += smem[threadIdx.x + s];
        __syncthreads();
    }
    if (threadIdx.x == 0) u_w3[st] = smem[0];
}

__global__ void build_q_w2_kernel(
    const uint8_t* __restrict__ w2_u8,
    const double* __restrict__ w2_w,
    const int* __restrict__ b_off,
    const int* __restrict__ b_cnt,
    const int* __restrict__ pair_s1,
    const int* __restrict__ pair_s2,
    int n_pairs,
    GpuTables t,
    double* __restrict__ u_w2_diag,
    double* __restrict__ q_w2
) {
    int pid = blockIdx.x;
    if (pid >= n_pairs) return;
    int st1 = pair_s1[pid];
    int st2 = pair_s2[pid];
    int s1, k1, s2, k2;
    state_to_slot_key(st1, s1, k1);
    state_to_slot_key(st2, s2, k2);

    int bucket = s1 * 26 + s2;
    int start = b_off[bucket];
    int count = b_cnt[bucket];

    double acc = 0.0;
    for (int j = threadIdx.x; j < count; j += blockDim.x) {
        const uint8_t* r = w2_u8 + (size_t)(start + j) * 8;
        int idx[6] = {(int)r[0], k1, (int)r[2], k2, (int)r[4], (int)r[5]};
        acc += w2_w[start + j] * motor_cost_dev(idx, (int)r[6], t);
    }
    __shared__ double smem[128];
    smem[threadIdx.x] = acc;
    __syncthreads();
    for (int s = blockDim.x / 2; s > 0; s >>= 1) {
        if (threadIdx.x < s) smem[threadIdx.x] += smem[threadIdx.x + s];
        __syncthreads();
    }
    if (threadIdx.x == 0) {
        if (st1 == st2) u_w2_diag[st1] = smem[0];
        else q_w2[st1 * N_STATES + st2] = smem[0];
    }
}

__global__ void symmetrize_q_kernel(const double* __restrict__ q_in, double* __restrict__ q_sym) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= N_STATES * N_STATES) return;
    int r = i / N_STATES;
    int c = i % N_STATES;
    q_sym[i] = q_in[r * N_STATES + c] + q_in[c * N_STATES + r];
}

__global__ void score_perms_kernel(
    const uint8_t* __restrict__ perms,
    int n_perms,
    const double* __restrict__ u_char,
    const double* __restrict__ u_w3,
    const double* __restrict__ u_w2_diag,
    const double* __restrict__ u_bias,
    const double* __restrict__ q_w2_sym,
    double inv_w0, double inv_w1, double inv_w2,
    double cog0, double cog1, double cog2,
    double w3_const_motor,
    double p_w4_v52, double p_w4_dbl,
    double ref_eff0, double ref_eff1, double ref_eff2,
    double ref_dbl0, double ref_dbl1, double ref_dbl2,
    double* __restrict__ out
) {
    int tid = blockIdx.x * blockDim.x + threadIdx.x;
    if (tid >= n_perms) return;

    const uint8_t* p = perms + (size_t)tid * N_SLOTS;
    int st[N_SLOTS];
    double m_char = 0.0;
    double m_w3 = w3_const_motor;
    double m_w2 = 0.0;
    double bias = 0.0;

    #pragma unroll
    for (int s = 0; s < N_SLOTS; ++s) {
        int idx = c_slot_state_base[s] + (int)p[s];
        st[s] = idx;
        m_char += u_char[idx];
        m_w3 += u_w3[idx];
        m_w2 += u_w2_diag[idx];
        bias += u_bias[idx];
    }

    for (int s1 = 0; s1 < N_SLOTS; ++s1) {
        const double* row = q_w2_sym + st[s1] * N_STATES;
        for (int s2 = s1 + 1; s2 < N_SLOTS; ++s2) {
            m_w2 += row[st[s2]];
        }
    }

    double mc0 = m_char * inv_w0;
    double mc1 = m_w2 * inv_w1;
    double mc2 = m_w3 * inv_w2;

    double r0 = (mc0 + cog0) / ref_eff0;
    double r1 = (mc1 + cog1) / ref_eff1;
    double r2 = (mc2 + cog2) / ref_eff2;
    double p_v52 = r0*r0*r0*r0 + 3.0*r1*r1*r1*r1 + r2*r2*r2*r2 + p_w4_v52;

    double d0 = (mc0 + 2.0 * cog0) / ref_dbl0;
    double d1 = (mc1 + 2.0 * cog1) / ref_dbl1;
    double d2 = (mc2 + 2.0 * cog2) / ref_dbl2;
    double p_dbl = d0*d0*d0*d0 + 3.0*d1*d1*d1*d1 + d2*d2*d2*d2 + p_w4_dbl;

    out[(size_t)tid * 2]     = 10.0 * pow(p_v52 / 6.0, 0.25) + bias;
    out[(size_t)tid * 2 + 1] = 10.0 * pow(p_dbl / 6.0, 0.25) + 1.45 * bias;
}

static void alloc_upload(float** dst, const float* src, size_t count) {
    cudaMalloc((void**)dst, count * sizeof(float));
    cudaMemcpy(*dst, src, count * sizeof(float), cudaMemcpyHostToDevice);
}

API int gpu_init(
    const float* m_l2, const float* m_l3i1, const float* m_l3i2,
    const float* m_l4i1, const float* m_l4i2, const float* m_l4i3,
    const float* e_l2, const float* e_l3i1, const float* e_l3i2,
    const float* e_l4i1, const float* e_l4i2, const float* e_l4i3,
    const double* ref_v52_motor, const double* ref_v52_cog
) {
    if (g_gpu) return 0;
    int dev_count = 0;
    if (cudaGetDeviceCount(&dev_count) != cudaSuccess || dev_count < 1) return -1;
    cudaSetDevice(0);

    auto* g = new GpuContext();
    alloc_upload(&g->t.m_l2, m_l2, 900);
    alloc_upload(&g->t.m_l3i1, m_l3i1, 27000);
    alloc_upload(&g->t.m_l3i2, m_l3i2, 27000);
    alloc_upload(&g->t.m_l4i1, m_l4i1, 27000);
    alloc_upload(&g->t.m_l4i2, m_l4i2, 810000);
    alloc_upload(&g->t.m_l4i3, m_l4i3, 27000);
    alloc_upload(&g->t.e_l2, e_l2, 900);
    alloc_upload(&g->t.e_l3i1, e_l3i1, 27000);
    alloc_upload(&g->t.e_l3i2, e_l3i2, 27000);
    alloc_upload(&g->t.e_l4i1, e_l4i1, 27000);
    alloc_upload(&g->t.e_l4i2, e_l4i2, 810000);
    alloc_upload(&g->t.e_l4i3, e_l4i3, 27000);

    for (int k = 0; k < 4; ++k) {
        g->ref_v52_motor[k] = ref_v52_motor[k];
        g->ref_v52_cog[k] = ref_v52_cog[k];
    }

    cudaMalloc(&g->d_b_off, 677 * sizeof(int));
    cudaMalloc(&g->d_b_cnt, 676 * sizeof(int));
    cudaMalloc(&g->d_u_char, N_STATES * sizeof(double));
    cudaMalloc(&g->d_u_w3, N_STATES * sizeof(double));
    cudaMalloc(&g->d_u_w2_diag, N_STATES * sizeof(double));
    cudaMalloc(&g->d_u_bias, N_STATES * sizeof(double));
    cudaMemset(g->d_u_bias, 0, N_STATES * sizeof(double));
    cudaMalloc(&g->d_q_w2, N_STATES * N_STATES * sizeof(double));
    cudaMalloc(&g->d_q_w2_sym, N_STATES * N_STATES * sizeof(double));
    cudaMalloc(&g->d_pair_s1, N_STATES * N_STATES * sizeof(int));
    cudaMalloc(&g->d_pair_s2, N_STATES * N_STATES * sizeof(int));

    g_gpu = g;
    return 0;
}

static inline double host_motor_l3(const uint8_t* r, const float* m3i1, const float* m3i2) {
    int tri = ((int)r[0] * 30 + (int)r[1]) * 30 + (int)r[2];
    return (double)m3i1[tri] + (double)m3i2[tri];
}

API int gpu_prepare_layout(
    const uint8_t* char_u8, const double* char_w, int n_char,
    const uint8_t* w2_u8, const double* w2_w, int n_w2,
    const uint8_t* w3_u8, const double* w3_w, int n_w3,
    const float* host_m_l3i1, const float* host_m_l3i2,
    const double* meta
) {
    if (!g_gpu) return -1;
    auto* g = g_gpu;
    for (int k = 0; k < 4; ++k) {
        g->weights[k] = meta[k];
        g->cog_tot[k] = meta[4 + k];
    }
    g->w4_const_motor = meta[8];

    // Compute constant w3 len==3 motor cost on CPU (tiny)
    double w3c = 0.0;
    for (int i = 0; i < n_w3; ++i) {
        const uint8_t* r = w3_u8 + (size_t)i * 8;
        if (r[6] == 3) w3c += w3_w[i] * host_motor_l3(r, host_m_l3i1, host_m_l3i2);
    }
    g->w3_const_motor = w3c;

    // Bucket-sort w2 rows by (r1_slot * 26 + r2_slot)
    std::vector<int> b_cnt(676, 0);
    for (int i = 0; i < n_w2; ++i) {
        const uint8_t* r = w2_u8 + (size_t)i * 8;
        b_cnt[(int)r[1] * 26 + (int)r[3]]++;
    }
    std::vector<int> b_off(677, 0);
    for (int b = 0; b < 676; ++b) b_off[b + 1] = b_off[b] + b_cnt[b];
    std::vector<int> cur = b_off;
    std::vector<uint8_t> sorted_u8((size_t)n_w2 * 8);
    std::vector<double> sorted_w(n_w2);
    for (int i = 0; i < n_w2; ++i) {
        const uint8_t* r = w2_u8 + (size_t)i * 8;
        int b = (int)r[1] * 26 + (int)r[3];
        int pos = cur[b]++;
        std::memcpy(sorted_u8.data() + (size_t)pos * 8, r, 8);
        sorted_w[pos] = w2_w[i];
    }

    // Build non-empty pair list
    static const int slot_base[26] = {
        0,10,20,30,40,50,60,70,80,90,
        100,109,118,127,136,145,154,163,172,
        181,188,195,202,209,216,223
    };
    static const int slot_len[26] = {
        10,10,10,10,10,10,10,10,10,10,
        9,9,9,9,9,9,9,9,9,
        7,7,7,7,7,7,7
    };
    std::vector<int> ps1, ps2;
    ps1.reserve(N_STATES * N_STATES);
    ps2.reserve(N_STATES * N_STATES);
    for (int s1 = 0; s1 < 26; ++s1) {
        for (int s2 = 0; s2 < 26; ++s2) {
            if (b_cnt[s1 * 26 + s2] == 0) continue;
            if (s1 == s2) {
                for (int o = 0; o < slot_len[s1]; ++o) {
                    int st = slot_base[s1] + o;
                    ps1.push_back(st);
                    ps2.push_back(st);
                }
            } else {
                for (int o1 = 0; o1 < slot_len[s1]; ++o1) {
                    int st1 = slot_base[s1] + o1;
                    for (int o2 = 0; o2 < slot_len[s2]; ++o2) {
                        int st2 = slot_base[s2] + o2;
                        ps1.push_back(st1);
                        ps2.push_back(st2);
                    }
                }
            }
        }
    }

    // Ensure device capacities
    if (n_char > g->char_cap) {
        cudaFree(g->d_char_u8); cudaFree(g->d_char_w);
        g->char_cap = n_char + 1024;
        cudaMalloc(&g->d_char_u8, (size_t)g->char_cap * 8);
        cudaMalloc(&g->d_char_w, (size_t)g->char_cap * sizeof(double));
    }
    if (n_w2 > g->w2_cap) {
        cudaFree(g->d_w2_u8); cudaFree(g->d_w2_w);
        g->w2_cap = n_w2 + 4096;
        cudaMalloc(&g->d_w2_u8, (size_t)g->w2_cap * 8);
        cudaMalloc(&g->d_w2_w, (size_t)g->w2_cap * sizeof(double));
    }
    if (n_w3 > g->w3_cap) {
        cudaFree(g->d_w3_u8); cudaFree(g->d_w3_w);
        g->w3_cap = n_w3 + 4096;
        cudaMalloc(&g->d_w3_u8, (size_t)g->w3_cap * 8);
        cudaMalloc(&g->d_w3_w, (size_t)g->w3_cap * sizeof(double));
    }

    cudaMemcpy(g->d_char_u8, char_u8, (size_t)n_char * 8, cudaMemcpyHostToDevice);
    cudaMemcpy(g->d_char_w, char_w, (size_t)n_char * sizeof(double), cudaMemcpyHostToDevice);
    cudaMemcpy(g->d_w2_u8, sorted_u8.data(), (size_t)n_w2 * 8, cudaMemcpyHostToDevice);
    cudaMemcpy(g->d_w2_w, sorted_w.data(), (size_t)n_w2 * sizeof(double), cudaMemcpyHostToDevice);
    cudaMemcpy(g->d_w3_u8, w3_u8, (size_t)n_w3 * 8, cudaMemcpyHostToDevice);
    cudaMemcpy(g->d_w3_w, w3_w, (size_t)n_w3 * sizeof(double), cudaMemcpyHostToDevice);
    cudaMemcpy(g->d_b_off, b_off.data(), 677 * sizeof(int), cudaMemcpyHostToDevice);
    cudaMemcpy(g->d_b_cnt, b_cnt.data(), 676 * sizeof(int), cudaMemcpyHostToDevice);
    cudaMemcpy(g->d_pair_s1, ps1.data(), ps1.size() * sizeof(int), cudaMemcpyHostToDevice);
    cudaMemcpy(g->d_pair_s2, ps2.data(), ps2.size() * sizeof(int), cudaMemcpyHostToDevice);

    cudaMemset(g->d_u_char, 0, N_STATES * sizeof(double));
    cudaMemset(g->d_u_w3, 0, N_STATES * sizeof(double));
    cudaMemset(g->d_u_w2_diag, 0, N_STATES * sizeof(double));
    cudaMemset(g->d_q_w2, 0, N_STATES * N_STATES * sizeof(double));

    build_u_char_kernel<<<N_STATES, 256>>>(g->d_char_u8, g->d_char_w, n_char, g->t, g->d_u_char);
    build_u_w3_kernel<<<N_STATES, 256>>>(g->d_w3_u8, g->d_w3_w, n_w3, g->t, g->d_u_w3);
    if (!ps1.empty()) {
        build_q_w2_kernel<<<(int)ps1.size(), 128>>>(
            g->d_w2_u8, g->d_w2_w, g->d_b_off, g->d_b_cnt,
            g->d_pair_s1, g->d_pair_s2, (int)ps1.size(),
            g->t, g->d_u_w2_diag, g->d_q_w2
        );
    }
    int total_q = N_STATES * N_STATES;
    symmetrize_q_kernel<<<(total_q + 255) / 256, 256>>>(g->d_q_w2, g->d_q_w2_sym);
    return (cudaDeviceSynchronize() == cudaSuccess) ? 0 : -2;
}

API int gpu_set_bias(const double* u_bias) {
    if (!g_gpu) return -1;
    if (!u_bias) {
        cudaMemset(g_gpu->d_u_bias, 0, N_STATES * sizeof(double));
    } else {
        cudaMemcpy(g_gpu->d_u_bias, u_bias, N_STATES * sizeof(double), cudaMemcpyHostToDevice);
    }
    return 0;
}

API int gpu_score_perms(const uint8_t* perms, int n_perms, double* out_scores) {
    if (!g_gpu) return -1;
    auto* g = g_gpu;
    if (n_perms > g->perm_cap) {
        cudaFree(g->d_perms);
        cudaFree(g->d_out);
        g->perm_cap = n_perms;
        g->out_cap = n_perms;
        cudaMalloc(&g->d_perms, (size_t)g->perm_cap * N_SLOTS);
        cudaMalloc(&g->d_out, (size_t)g->out_cap * 2 * sizeof(double));
    }
    cudaMemcpy(g->d_perms, perms, (size_t)n_perms * N_SLOTS, cudaMemcpyHostToDevice);

    double inv_w0 = 1.0 / g->weights[0];
    double inv_w1 = 1.0 / g->weights[1];
    double inv_w2 = 1.0 / g->weights[2];
    double inv_w3 = 1.0 / g->weights[3];
    double cog0 = g->cog_tot[0] * inv_w0;
    double cog1 = g->cog_tot[1] * inv_w1;
    double cog2 = g->cog_tot[2] * inv_w2;
    double cog3 = g->cog_tot[3] * inv_w3;

    double ref_eff0 = g->ref_v52_motor[0] + g->ref_v52_cog[0];
    double ref_eff1 = g->ref_v52_motor[1] + g->ref_v52_cog[1];
    double ref_eff2 = g->ref_v52_motor[2] + g->ref_v52_cog[2];
    double ref_eff3 = g->ref_v52_motor[3] + g->ref_v52_cog[3];

    double ref_dbl0 = g->ref_v52_motor[0] + 2.0 * g->ref_v52_cog[0];
    double ref_dbl1 = g->ref_v52_motor[1] + 2.0 * g->ref_v52_cog[1];
    double ref_dbl2 = g->ref_v52_motor[2] + 2.0 * g->ref_v52_cog[2];
    double ref_dbl3 = g->ref_v52_motor[3] + 2.0 * g->ref_v52_cog[3];

    double mc3 = g->w4_const_motor * inv_w3;
    double r3 = (mc3 + cog3) / ref_eff3;
    double d3 = (mc3 + 2.0 * cog3) / ref_dbl3;
    double p_w4_v52 = r3*r3*r3*r3;
    double p_w4_dbl = d3*d3*d3*d3;

    int threads = 256;
    int blocks = (n_perms + threads - 1) / threads;
    score_perms_kernel<<<blocks, threads>>>(
        g->d_perms, n_perms,
        g->d_u_char, g->d_u_w3, g->d_u_w2_diag, g->d_u_bias, g->d_q_w2_sym,
        inv_w0, inv_w1, inv_w2,
        cog0, cog1, cog2,
        g->w3_const_motor,
        p_w4_v52, p_w4_dbl,
        ref_eff0, ref_eff1, ref_eff2,
        ref_dbl0, ref_dbl1, ref_dbl2,
        g->d_out
    );
    if (cudaDeviceSynchronize() != cudaSuccess) return -2;
    cudaMemcpy(out_scores, g->d_out, (size_t)n_perms * 2 * sizeof(double), cudaMemcpyDeviceToHost);
    return 0;
}
