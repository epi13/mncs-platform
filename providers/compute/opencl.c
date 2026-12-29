// One process per mncs.compute.matmul-u8-sat.v1 request.
// Build with OpenCL 1.2 headers and the host ICD loader.
#define CL_TARGET_OPENCL_VERSION 120
#include <CL/cl.h>
#include <stdio.h>
#include <string.h>

static const char *source =
    "__kernel void product(__global const uchar *x, __global uchar *out, uint n) {"
    " uint i=get_global_id(0), sum=0;"
    " for(uint k=0;k<n;k++) sum+=x[i/n*n+k]*x[n*n+k*n+i%n];"
    " out[i]=convert_uchar_sat(sum);"
    "}";

static int execute(cl_device_id device, unsigned char *input, cl_uint n,
                   unsigned char *output) {
    size_t count = n*n;
    cl_int err;
    cl_context context = clCreateContext(NULL, 1, &device, NULL, NULL, &err);
    if (err != CL_SUCCESS) return 0;
    cl_command_queue queue = NULL;
    cl_program program = NULL;
    cl_kernel kernel = NULL;
    cl_mem a = NULL, b = NULL;
    int ok = 0;
#define CHECK(call) do { err = (call); if (err != CL_SUCCESS) goto done; } while (0)
    queue = clCreateCommandQueue(context, device, 0, &err);
    CHECK(err);
    program = clCreateProgramWithSource(context, 1, &source, NULL, &err);
    CHECK(err);
    CHECK(clBuildProgram(program, 1, &device, NULL, NULL, NULL));
    kernel = clCreateKernel(program, "product", &err);
    CHECK(err);
    a = clCreateBuffer(context, CL_MEM_READ_ONLY | CL_MEM_COPY_HOST_PTR,
                       2*count, input, &err);
    CHECK(err);
    b = clCreateBuffer(context, CL_MEM_WRITE_ONLY, count, NULL, &err);
    CHECK(err);
    CHECK(clSetKernelArg(kernel, 0, sizeof a, &a));
    CHECK(clSetKernelArg(kernel, 1, sizeof b, &b));
    CHECK(clSetKernelArg(kernel, 2, sizeof n, &n));
    CHECK(clEnqueueNDRangeKernel(queue, kernel, 1, NULL, &count, NULL, 0, NULL, NULL));
    CHECK(clEnqueueReadBuffer(queue, b, CL_TRUE, 0, count, output, 0, NULL, NULL));
    ok = 1;
done:
    if (!ok) fprintf(stderr, "OpenCL error %d\n", err);
    if (b) clReleaseMemObject(b);
    if (a) clReleaseMemObject(a);
    if (kernel) clReleaseKernel(kernel);
    if (program) clReleaseProgram(program);
    if (queue) clReleaseCommandQueue(queue);
    clReleaseContext(context);
    return ok;
}

int main(int argc, char **argv) {
    cl_device_type type = CL_DEVICE_TYPE_GPU;
    if (argc == 2 && !strcmp(argv[1], "accelerator")) type = CL_DEVICE_TYPE_ACCELERATOR;
    else if (argc != 1) return 64;
    unsigned char input[2048], output[1024];
    int n = getchar();
    if (n < 1 || n > 32) return 64;
    size_t count = n*n;
    if (fread(input, 1, 2*count, stdin) != 2*count || getchar() != EOF || ferror(stdin))
        return 64;

    cl_platform_id platforms[16];
    cl_uint np = 0;
    if (clGetPlatformIDs(16, platforms, &np) != CL_SUCCESS) return 69;
    int attempted = 0;
    for (cl_uint p=0; p<np && p<16; ++p) {
        cl_device_id devices[32];
        cl_uint nd = 0;
        if (clGetDeviceIDs(platforms[p], type, 32, devices, &nd) != CL_SUCCESS) continue;
        for (cl_uint d=0; d<nd && d<32; ++d) {
            attempted = 1;
            if (!execute(devices[d], input, n, output)) continue;
            char name[512] = "unknown";
            clGetDeviceInfo(devices[d], CL_DEVICE_NAME, sizeof name, name, NULL);
            fprintf(stderr, "OpenCL %s %.511s\n", argc == 1 ? "GPU" : "accelerator", name);
            return fwrite(output, 1, count, stdout) == count && !fflush(stdout) ? 0 : 74;
        }
    }
    return attempted ? 70 : 69;
}
