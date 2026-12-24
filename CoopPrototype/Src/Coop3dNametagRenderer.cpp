#include "Coop3dNametagRenderer.h"
#include "Coop3dNametagRaster.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <iomanip>
#include <sstream>

#include <Prey/CryCore/Platform/CryWindows.h>
#include <Prey/CryMath/Cry_Camera.h>
#include <Prey/CryMath/Cry_XOptimise.h>
#include <Prey/CryRenderer/IRenderer.h>
#include <Prey/CrySystem/ISystem.h>
#include <Prey/RenderDll/Common/Textures/Texture.h>
#include <Prey/RenderDll/XRenderD3D9/DriverD3D.h>

#include <d3d11.h>
#include <d3dcompiler.h>

namespace
{
constexpr uint64_t kPeerTextureEvictFrames = 120u;

struct alignas(16) NametagCB
{
    float viewMatrix[16];
    float projMatrix[16];
    float params[4];       // x = farPlane, y = alpha, z = hasSceneZ, w = depthBiasMeters
    float screenParams[4]; // x = 1/bbW, y = 1/bbH, z = isDowned, w = 0
};

static const char* kNametagHlsl = R"(
cbuffer NametagCB : register(b0)
{
    row_major float4x4 gView;
    row_major float4x4 gProj;
    float4 gParams;       // x = farPlane, y = alpha, z = hasSceneZ, w = depthBiasMeters
    float4 gScreenParams; // x = 1/bbW, y = 1/bbH, z = isDowned, w = 0
};

Texture2D gTex : register(t0);
Texture2D<float4> gSceneZ : register(t1);
SamplerState gLinear : register(s0);

struct VSIn
{
    float3 pos : POSITION;
    float2 uv  : TEXCOORD0;
};

struct VSOut
{
    float4 pos       : SV_Position;
    float2 uv        : TEXCOORD0;
    float  viewDepth : TEXCOORD1;
};

VSOut VSMain(VSIn i)
{
    VSOut o;
    float4 viewPos = mul(float4(i.pos, 1.0), gView);
    o.pos = mul(viewPos, gProj);
    o.uv = i.uv;
    o.viewDepth = -viewPos.z;
    return o;
}

float4 PSMain(VSOut i) : SV_Target
{
    float4 col = gTex.Sample(gLinear, i.uv);
    col.a *= gParams.y;
    if (col.a < 0.01)
        discard;

    if (gParams.z > 0.5)
    {
        uint zw = 0;
        uint zh = 0;
        gSceneZ.GetDimensions(zw, zh);
        if (zw > 0 && zh > 0)
        {
            float2 normUv = i.pos.xy * gScreenParams.xy;
            int2 zPix = clamp(int2(normUv * float2((float)zw, (float)zh)), int2(0, 0), int2((int)zw - 1, (int)zh - 1));
            float sceneDepth = gSceneZ.Load(int3(zPix, 0)).r;
            float sceneDepthMeters = sceneDepth * gParams.x;
            if (sceneDepth > 0.0 && i.viewDepth > sceneDepthMeters + gParams.w)
            {
                if (gScreenParams.z > 0.5)
                    col.a *= 0.40;
                else
                    discard;
            }
        }
    }

    return col;
}
)";

float HalfToFloat(uint16_t h)
{
    const uint32_t sign = (static_cast<uint32_t>(h & 0x8000u)) << 16;
    const uint32_t exp = (h >> 10) & 0x1Fu;
    const uint32_t mant = h & 0x03FFu;
    uint32_t out = 0;
    if (exp == 0)
    {
        if (mant == 0)
        {
            out = sign;
        }
        else
        {
            float f = static_cast<float>(mant) / 1024.0f;
            f = std::ldexp(f, -14);
            return (h & 0x8000u) ? -f : f;
        }
    }
    else if (exp == 31)
    {
        out = sign | 0x7F800000u | (mant << 13);
    }
    else
    {
        out = sign | ((exp + 112u) << 23) | (mant << 13);
    }
    float res = 0.0f;
    std::memcpy(&res, &out, sizeof(res));
    return res;
}

float DecodeSingleChannelTexel(const void* data, DXGI_FORMAT fmt)
{
    if (!data)
        return -1.0f;
    switch (fmt)
    {
    case DXGI_FORMAT_R32_FLOAT:
    case DXGI_FORMAT_R32_TYPELESS:
    case DXGI_FORMAT_R32G32B32A32_FLOAT:
    case DXGI_FORMAT_R32G32_FLOAT:
    case DXGI_FORMAT_D32_FLOAT:
    {
        float v = 0.0f;
        std::memcpy(&v, data, sizeof(v));
        return v;
    }
    case DXGI_FORMAT_R16_FLOAT:
    case DXGI_FORMAT_R16G16_FLOAT:
    case DXGI_FORMAT_R16G16B16A16_FLOAT:
    {
        uint16_t h = 0;
        std::memcpy(&h, data, sizeof(h));
        return HalfToFloat(h);
    }
    case DXGI_FORMAT_R16_UNORM:
    case DXGI_FORMAT_D16_UNORM:
    {
        uint16_t u = 0;
        std::memcpy(&u, data, sizeof(u));
        return static_cast<float>(u) / 65535.0f;
    }
    case DXGI_FORMAT_R8_UNORM:
    case DXGI_FORMAT_R8G8B8A8_UNORM:
    {
        const uint8_t b = *static_cast<const uint8_t*>(data);
        return static_cast<float>(b) / 255.0f;
    }
    default:
        return -2.0f;
    }
}

void MulRowVecMat4(const float v[4], const float m[16], float out[4])
{
    for (int col = 0; col < 4; ++col)
    {
        out[col] = v[0] * m[0 * 4 + col] +
            v[1] * m[1 * 4 + col] +
            v[2] * m[2 * 4 + col] +
            v[3] * m[3 * 4 + col];
    }
}

template <typename T>
void SafeRelease(T*& p)
{
    if (p)
    {
        p->Release();
        p = nullptr;
    }
}

struct D3D11StateGuard
{
    ID3D11DeviceContext* ctx = nullptr;
    ID3D11RenderTargetView* rtv = nullptr;
    ID3D11DepthStencilView* dsv = nullptr;
    UINT numViewports = 1;
    D3D11_VIEWPORT viewport{};
    ID3D11VertexShader* vs = nullptr;
    ID3D11PixelShader* ps = nullptr;
    ID3D11InputLayout* il = nullptr;
    D3D11_PRIMITIVE_TOPOLOGY topo = D3D11_PRIMITIVE_TOPOLOGY_UNDEFINED;
    ID3D11Buffer* vb = nullptr;
    UINT vbStride = 0;
    UINT vbOffset = 0;
    ID3D11RasterizerState* rs = nullptr;
    ID3D11BlendState* bs = nullptr;
    FLOAT blendFactor[4]{};
    UINT sampleMask = 0xFFFFFFFFu;
    ID3D11DepthStencilState* dss = nullptr;
    UINT stencilRef = 0;
    ID3D11ShaderResourceView* psSrvs[2]{};
    ID3D11SamplerState* psSampler = nullptr;
    ID3D11Buffer* vsCb = nullptr;
    ID3D11Buffer* psCb = nullptr;

    explicit D3D11StateGuard(ID3D11DeviceContext* c) : ctx(c)
    {
        if (!ctx)
            return;
        ctx->OMGetRenderTargets(1, &rtv, &dsv);
        ctx->RSGetViewports(&numViewports, &viewport);
        ctx->VSGetShader(&vs, nullptr, nullptr);
        ctx->PSGetShader(&ps, nullptr, nullptr);
        ctx->IAGetInputLayout(&il);
        ctx->IAGetPrimitiveTopology(&topo);
        ctx->IAGetVertexBuffers(0, 1, &vb, &vbStride, &vbOffset);
        ctx->RSGetState(&rs);
        ctx->OMGetBlendState(&bs, blendFactor, &sampleMask);
        ctx->OMGetDepthStencilState(&dss, &stencilRef);
        ctx->PSGetShaderResources(0, 2, psSrvs);
        ctx->PSGetSamplers(0, 1, &psSampler);
        ctx->VSGetConstantBuffers(0, 1, &vsCb);
        ctx->PSGetConstantBuffers(0, 1, &psCb);
    }

    ~D3D11StateGuard()
    {
        if (!ctx)
            return;
        ctx->OMSetRenderTargets(1, &rtv, dsv);
        if (numViewports > 0)
            ctx->RSSetViewports(numViewports, &viewport);
        ctx->VSSetShader(vs, nullptr, 0);
        ctx->PSSetShader(ps, nullptr, 0);
        ctx->IASetInputLayout(il);
        ctx->IASetPrimitiveTopology(topo);
        ctx->IASetVertexBuffers(0, 1, &vb, &vbStride, &vbOffset);
        ctx->RSSetState(rs);
        ctx->OMSetBlendState(bs, blendFactor, sampleMask);
        ctx->OMSetDepthStencilState(dss, stencilRef);
        ctx->PSSetShaderResources(0, 2, psSrvs);
        ctx->PSSetSamplers(0, 1, &psSampler);
        ctx->VSSetConstantBuffers(0, 1, &vsCb);
        ctx->PSSetConstantBuffers(0, 1, &psCb);

        SafeRelease(rtv);
        SafeRelease(dsv);
        SafeRelease(vs);
        SafeRelease(ps);
        SafeRelease(il);
        SafeRelease(vb);
        SafeRelease(rs);
        SafeRelease(bs);
        SafeRelease(dss);
        SafeRelease(psSrvs[0]);
        SafeRelease(psSrvs[1]);
        SafeRelease(psSampler);
        SafeRelease(vsCb);
        SafeRelease(psCb);
    }
};
} // namespace

Coop3dNametagRenderer::~Coop3dNametagRenderer()
{
    ReleasePipelineResources();
}

void Coop3dNametagRenderer::PublishFrame(FrameSnapshot snapshot)
{
    std::lock_guard<std::mutex> lock(m_frameMutex);
    m_pendingFrame = std::move(snapshot);
}

void Coop3dNametagRenderer::ClearFrame()
{
    std::lock_guard<std::mutex> lock(m_frameMutex);
    m_pendingFrame.valid = false;
    m_pendingFrame.quads.clear();
}

void Coop3dNametagRenderer::RequestDepthProbe()
{
    m_depthProbeRequested.store(true, std::memory_order_relaxed);
}

bool Coop3dNametagRenderer::EnsurePipelineResources(void* d3dDevicePtr)
{
    if (m_shaderOk)
        return true;
    if (m_initAttempted || !d3dDevicePtr)
        return false;

    m_initAttempted = true;
    auto* device = static_cast<ID3D11Device*>(d3dDevicePtr);
    auto setErr = [this](const std::string& e)
    {
        std::lock_guard<std::mutex> lock(m_errMutex);
        m_lastError = e;
    };

    ID3DBlob* vsBlob = nullptr;
    ID3DBlob* psBlob = nullptr;
    ID3DBlob* errBlob = nullptr;

    HRESULT hr = D3DCompile(
        kNametagHlsl,
        std::strlen(kNametagHlsl),
        "Coop3dNametag.hlsl",
        nullptr,
        nullptr,
        "VSMain",
        "vs_4_0",
        D3DCOMPILE_OPTIMIZATION_LEVEL3,
        0,
        &vsBlob,
        &errBlob);
    if (FAILED(hr) || !vsBlob)
    {
        const std::string msg = errBlob && errBlob->GetBufferPointer()
            ? std::string(static_cast<const char*>(errBlob->GetBufferPointer()), errBlob->GetBufferSize())
            : "vs_compile_failed";
        SafeRelease(errBlob);
        SafeRelease(vsBlob);
        setErr("vs_" + msg);
        return false;
    }
    SafeRelease(errBlob);

    hr = D3DCompile(
        kNametagHlsl,
        std::strlen(kNametagHlsl),
        "Coop3dNametag.hlsl",
        nullptr,
        nullptr,
        "PSMain",
        "ps_4_0",
        D3DCOMPILE_OPTIMIZATION_LEVEL3,
        0,
        &psBlob,
        &errBlob);
    if (FAILED(hr) || !psBlob)
    {
        const std::string msg = errBlob && errBlob->GetBufferPointer()
            ? std::string(static_cast<const char*>(errBlob->GetBufferPointer()), errBlob->GetBufferSize())
            : "ps_compile_failed";
        SafeRelease(errBlob);
        SafeRelease(vsBlob);
        SafeRelease(psBlob);
        setErr("ps_" + msg);
        return false;
    }
    SafeRelease(errBlob);

    hr = device->CreateVertexShader(vsBlob->GetBufferPointer(), vsBlob->GetBufferSize(), nullptr, &m_vs);
    if (FAILED(hr) || !m_vs)
    {
        SafeRelease(vsBlob);
        SafeRelease(psBlob);
        setErr("create_vs_failed");
        return false;
    }

    hr = device->CreatePixelShader(psBlob->GetBufferPointer(), psBlob->GetBufferSize(), nullptr, &m_ps);
    SafeRelease(psBlob);
    if (FAILED(hr) || !m_ps)
    {
        SafeRelease(vsBlob);
        ReleasePipelineResources();
        setErr("create_ps_failed");
        return false;
    }

    D3D11_INPUT_ELEMENT_DESC layoutDesc[] = {
        { "POSITION", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 0, D3D11_INPUT_PER_VERTEX_DATA, 0 },
        { "TEXCOORD", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 12, D3D11_INPUT_PER_VERTEX_DATA, 0 },
    };
    hr = device->CreateInputLayout(layoutDesc, 2, vsBlob->GetBufferPointer(), vsBlob->GetBufferSize(), &m_inputLayout);
    SafeRelease(vsBlob);
    if (FAILED(hr) || !m_inputLayout)
    {
        ReleasePipelineResources();
        setErr("create_il_failed");
        return false;
    }

    D3D11_BUFFER_DESC vbDesc = {};
    vbDesc.ByteWidth = sizeof(Vertex) * 6;
    vbDesc.Usage = D3D11_USAGE_DYNAMIC;
    vbDesc.BindFlags = D3D11_BIND_VERTEX_BUFFER;
    vbDesc.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    hr = device->CreateBuffer(&vbDesc, nullptr, &m_vb);
    if (FAILED(hr) || !m_vb)
    {
        ReleasePipelineResources();
        setErr("create_vb_failed");
        return false;
    }

    D3D11_BUFFER_DESC cbDesc = {};
    cbDesc.ByteWidth = sizeof(NametagCB);
    cbDesc.Usage = D3D11_USAGE_DYNAMIC;
    cbDesc.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
    cbDesc.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    hr = device->CreateBuffer(&cbDesc, nullptr, &m_cb);
    if (FAILED(hr) || !m_cb)
    {
        ReleasePipelineResources();
        setErr("create_cb_failed");
        return false;
    }

    D3D11_BLEND_DESC blendDesc = {};
    blendDesc.RenderTarget[0].BlendEnable = TRUE;
    blendDesc.RenderTarget[0].SrcBlend = D3D11_BLEND_SRC_ALPHA;
    blendDesc.RenderTarget[0].DestBlend = D3D11_BLEND_INV_SRC_ALPHA;
    blendDesc.RenderTarget[0].BlendOp = D3D11_BLEND_OP_ADD;
    blendDesc.RenderTarget[0].SrcBlendAlpha = D3D11_BLEND_ONE;
    blendDesc.RenderTarget[0].DestBlendAlpha = D3D11_BLEND_INV_SRC_ALPHA;
    blendDesc.RenderTarget[0].BlendOpAlpha = D3D11_BLEND_OP_ADD;
    blendDesc.RenderTarget[0].RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_ALL;
    hr = device->CreateBlendState(&blendDesc, &m_blendState);
    if (FAILED(hr) || !m_blendState)
    {
        ReleasePipelineResources();
        setErr("create_bs_failed");
        return false;
    }

    D3D11_RASTERIZER_DESC rsDesc = {};
    rsDesc.FillMode = D3D11_FILL_SOLID;
    rsDesc.CullMode = D3D11_CULL_NONE;
    rsDesc.DepthClipEnable = TRUE;
    hr = device->CreateRasterizerState(&rsDesc, &m_rasterState);
    if (FAILED(hr) || !m_rasterState)
    {
        ReleasePipelineResources();
        setErr("create_rs_failed");
        return false;
    }

    D3D11_DEPTH_STENCIL_DESC dsDesc = {};
    dsDesc.DepthEnable = FALSE; // depth test performed in PS against s_ptexZTarget linear scene depth
    dsDesc.DepthWriteMask = D3D11_DEPTH_WRITE_MASK_ZERO;
    hr = device->CreateDepthStencilState(&dsDesc, &m_depthState);
    if (FAILED(hr) || !m_depthState)
    {
        ReleasePipelineResources();
        setErr("create_dss_failed");
        return false;
    }

    D3D11_SAMPLER_DESC sampDesc = {};
    sampDesc.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
    sampDesc.AddressU = D3D11_TEXTURE_ADDRESS_CLAMP;
    sampDesc.AddressV = D3D11_TEXTURE_ADDRESS_CLAMP;
    sampDesc.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
    sampDesc.MaxLOD = D3D11_FLOAT32_MAX;
    hr = device->CreateSamplerState(&sampDesc, &m_sampler);
    if (FAILED(hr) || !m_sampler)
    {
        ReleasePipelineResources();
        setErr("create_sampler_failed");
        return false;
    }

    m_shaderOk = true;
    setErr("none");
    return true;
}

void Coop3dNametagRenderer::ReleasePipelineResources()
{
    for (auto& entry : m_peerTextures)
    {
        SafeRelease(entry.second.srv);
        SafeRelease(entry.second.tex);
    }
    m_peerTextures.clear();

    SafeRelease(m_sampler);
    SafeRelease(m_depthState);
    SafeRelease(m_rasterState);
    SafeRelease(m_blendState);
    SafeRelease(m_cb);
    SafeRelease(m_vb);
    SafeRelease(m_inputLayout);
    SafeRelease(m_ps);
    SafeRelease(m_vs);
    m_shaderOk = false;
    m_initAttempted = false;
}

void Coop3dNametagRenderer::ShutdownOnRenderThread()
{
    ClearFrame();
    ReleasePipelineResources();
}

void Coop3dNametagRenderer::RenderOnRenderThread()
{
    m_rtCalls.fetch_add(1, std::memory_order_relaxed);
    m_rtDrawnQuads.store(0, std::memory_order_relaxed);

    FrameSnapshot frame;
    {
        std::lock_guard<std::mutex> lock(m_frameMutex);
        if (!m_pendingFrame.valid || m_pendingFrame.quads.empty())
            return;
        frame = m_pendingFrame;
    }

    if (!gEnv || !gEnv->pRenderer)
        return;

    auto* pRend = static_cast<CD3D9Renderer*>(gEnv->pRenderer);
    ID3D11Device* device = pRend->GetDevice().GetRealDevice();
    ID3D11DeviceContext* ctx = pRend->GetDeviceContext().GetRealDeviceContext();
    ID3D11RenderTargetView* backbufferRTV = pRend->m_pBackBuffer;
    if (!device || !ctx || !backbufferRTV)
    {
        std::lock_guard<std::mutex> lock(m_errMutex);
        m_lastError = !device ? "no_device" : (!ctx ? "no_ctx" : "no_backbuffer");
        return;
    }

    if (!EnsurePipelineResources(device))
        return;

    ++m_rtFrameCounter;

    // Resolve backbuffer dimensions safely
    UINT bbW = 0;
    UINT bbH = 0;
    ID3D11Resource* bbRes = nullptr;
    backbufferRTV->GetResource(&bbRes);
    if (bbRes)
    {
        ID3D11Texture2D* bbTex = nullptr;
        if (SUCCEEDED(bbRes->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&bbTex))) && bbTex)
        {
            D3D11_TEXTURE2D_DESC desc = {};
            bbTex->GetDesc(&desc);
            bbW = desc.Width;
            bbH = desc.Height;
            bbTex->Release();
        }
        bbRes->Release();
    }
    if (bbW == 0 || bbH == 0)
    {
        std::lock_guard<std::mutex> lock(m_errMutex);
        m_lastError = "invalid_bb_size";
        return;
    }
    m_bbW.store(bbW, std::memory_order_relaxed);
    m_bbH.store(bbH, std::memory_order_relaxed);

    // Resolve Prey scene linear depth texture SRV ($ZTarget)
    CTexture* zTarget = CTexture::s_ptexZTarget.Get() ? *CTexture::s_ptexZTarget : nullptr;
    ID3D11ShaderResourceView* zSrv = zTarget ? zTarget->m_pDeviceShaderResource : nullptr;
    m_hasZTarget.store(zSrv ? 1u : 0u, std::memory_order_relaxed);
    if (zTarget)
    {
        m_zW.store(static_cast<uint32_t>(std::max(0, static_cast<int>(zTarget->m_nWidth))), std::memory_order_relaxed);
        m_zH.store(static_cast<uint32_t>(std::max(0, static_cast<int>(zTarget->m_nHeight))), std::memory_order_relaxed);
    }
    else
    {
        m_zW.store(0, std::memory_order_relaxed);
        m_zH.store(0, std::memory_order_relaxed);
    }

    // Build view & projection cleanly from render-thread CCamera (m_CameraProjMatrix is View*Proj combined!).
    float activeView[16];
    float activeProj[16];
    std::memcpy(activeView, frame.viewMatrix, sizeof(activeView));
    std::memcpy(activeProj, frame.projMatrix, sizeof(activeProj));
    float activeFarPlane = std::max(1.0f, frame.farPlane);
    bool useRtCam = false;
    {
        const CCamera& rtCam = pRend->GetCamera();
        const float rtNear = rtCam.GetNearPlane();
        const float rtFar = rtCam.GetFarPlane();
        const float rtFov = rtCam.GetFov();
        const float rtAspect = rtCam.GetProjRatio();
        if (rtFar > 1.0f && rtNear > 0.0f && rtFov > 0.05f && rtFov < 3.0f && rtAspect > 0.2f)
        {
            const Vec3 rtPos = rtCam.GetPosition();
            const Matrix34& rtM = rtCam.GetMatrix();
            const Vec3 rtForward = rtM.GetColumn1().GetNormalizedSafe(Vec3(0.0f, 1.0f, 0.0f));
            const Vec3 rtUp = rtM.GetColumn2().GetNormalizedSafe(Vec3(0.0f, 0.0f, 1.0f));
            Matrix44A viewMat;
            Matrix44A projMat;
            mathMatrixLookAt(&viewMat, rtPos, rtPos + rtForward, rtUp);
            mathMatrixPerspectiveFov(&projMat, rtFov, rtAspect, rtNear, rtFar);
            std::memcpy(activeView, viewMat.GetData(), sizeof(activeView));
            std::memcpy(activeProj, projMat.GetData(), sizeof(activeProj));
            activeFarPlane = rtFar;
            useRtCam = true;
        }
    }
    m_useRtCam.store(useRtCam ? 1u : 0u, std::memory_order_relaxed);

    // Optional on-demand 1x1 staging readback of $ZTarget when coop_remote_marker_probe requests it.
    if (m_depthProbeRequested.exchange(false, std::memory_order_relaxed) && zSrv)
    {
        m_probeFarPlane.store(activeFarPlane, std::memory_order_relaxed);
        m_probeZCenter.store(-1.0f, std::memory_order_relaxed);
        m_probeZQuad.store(-1.0f, std::memory_order_relaxed);
        m_probeQuadDepthMeters.store(-1.0f, std::memory_order_relaxed);
        m_probeQuadUvX.store(-1.0f, std::memory_order_relaxed);
        m_probeQuadUvY.store(-1.0f, std::memory_order_relaxed);
        m_probeZFmt.store(0u, std::memory_order_relaxed);

        ID3D11Resource* zRes = nullptr;
        zSrv->GetResource(&zRes);
        ID3D11Texture2D* zTex = nullptr;
        if (zRes && SUCCEEDED(zRes->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&zTex))) && zTex)
        {
            D3D11_TEXTURE2D_DESC zDesc = {};
            zTex->GetDesc(&zDesc);
            m_probeZFmt.store(static_cast<uint32_t>(zDesc.Format), std::memory_order_relaxed);

            D3D11_TEXTURE2D_DESC stageDesc = {};
            stageDesc.Width = 1;
            stageDesc.Height = 1;
            stageDesc.MipLevels = 1;
            stageDesc.ArraySize = 1;
            stageDesc.Format = zDesc.Format;
            stageDesc.SampleDesc.Count = 1;
            stageDesc.Usage = D3D11_USAGE_STAGING;
            stageDesc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;

            ID3D11Texture2D* staging = nullptr;
            if (SUCCEEDED(device->CreateTexture2D(&stageDesc, nullptr, &staging)) && staging)
            {
                auto samplePixel = [&](UINT px, UINT py) -> float
                {
                    if (zDesc.Width == 0 || zDesc.Height == 0)
                        return -1.0f;
                    px = std::min(px, zDesc.Width - 1);
                    py = std::min(py, zDesc.Height - 1);
                    D3D11_BOX box = { px, py, 0, px + 1, py + 1, 1 };
                    ctx->CopySubresourceRegion(staging, 0, 0, 0, 0, zTex, 0, &box);
                    D3D11_MAPPED_SUBRESOURCE mapped = {};
                    float val = -1.0f;
                    if (SUCCEEDED(ctx->Map(staging, 0, D3D11_MAP_READ, 0, &mapped)))
                    {
                        val = DecodeSingleChannelTexel(mapped.pData, zDesc.Format);
                        ctx->Unmap(staging, 0);
                    }
                    return val;
                };

                m_probeZCenter.store(samplePixel(zDesc.Width / 2, zDesc.Height / 2), std::memory_order_relaxed);

                if (!frame.quads.empty())
                {
                    const BillboardQuadDraw& pq = frame.quads[0];
                    const float worldCenter[4] = {
                        (pq.v[0].x + pq.v[1].x + pq.v[2].x + pq.v[3].x) * 0.25f,
                        (pq.v[0].y + pq.v[1].y + pq.v[2].y + pq.v[3].y) * 0.25f,
                        (pq.v[0].z + pq.v[1].z + pq.v[2].z + pq.v[3].z) * 0.25f,
                        1.0f
                    };
                    float viewPos[4]{};
                    float clipPos[4]{};
                    MulRowVecMat4(worldCenter, activeView, viewPos);
                    MulRowVecMat4(viewPos, activeProj, clipPos);
                    m_probeQuadDepthMeters.store(-viewPos[2], std::memory_order_relaxed);
                    if (std::fabs(clipPos[3]) > 1e-4f)
                    {
                        const float ndcX = clipPos[0] / clipPos[3];
                        const float ndcY = clipPos[1] / clipPos[3];
                        const float uvX = ndcX * 0.5f + 0.5f;
                        const float uvY = 0.5f - ndcY * 0.5f;
                        m_probeQuadUvX.store(uvX, std::memory_order_relaxed);
                        m_probeQuadUvY.store(uvY, std::memory_order_relaxed);
                        if (uvX >= 0.0f && uvX <= 1.0f && uvY >= 0.0f && uvY <= 1.0f)
                        {
                            const UINT qx = static_cast<UINT>(uvX * static_cast<float>(zDesc.Width));
                            const UINT qy = static_cast<UINT>(uvY * static_cast<float>(zDesc.Height));
                            m_probeZQuad.store(samplePixel(qx, qy), std::memory_order_relaxed);
                        }
                    }
                }
                SafeRelease(staging);
            }
        }
        SafeRelease(zTex);
        SafeRelease(zRes);
    }

    D3D11StateGuard stateGuard(ctx);

    // Unbind DSV when binding s_ptexZTarget as SRV to avoid D3D11 hazard.
    ctx->OMSetRenderTargets(1, &backbufferRTV, nullptr);

    D3D11_VIEWPORT vp = {};
    vp.TopLeftX = 0.0f;
    vp.TopLeftY = 0.0f;
    vp.Width = static_cast<float>(bbW);
    vp.Height = static_cast<float>(bbH);
    vp.MinDepth = 0.0f;
    vp.MaxDepth = 1.0f;
    ctx->RSSetViewports(1, &vp);

    ctx->VSSetShader(m_vs, nullptr, 0);
    ctx->PSSetShader(m_ps, nullptr, 0);
    ctx->IASetInputLayout(m_inputLayout);
    ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);

    const UINT stride = sizeof(Vertex);
    const UINT offset = 0;
    ctx->IASetVertexBuffers(0, 1, &m_vb, &stride, &offset);
    ctx->RSSetState(m_rasterState);
    const FLOAT bf[4] = { 0, 0, 0, 0 };
    ctx->OMSetBlendState(m_blendState, bf, 0xFFFFFFFFu);
    ctx->OMSetDepthStencilState(m_depthState, 0);
    ctx->PSSetSamplers(0, 1, &m_sampler);
    ctx->PSSetShaderResources(1, 1, &zSrv);

    uint32_t drawn = 0;

    for (const BillboardQuadDraw& q : frame.quads)
    {
        if (q.alpha <= 0.01f)
            continue;

        PeerGpuTexture& gpuTex = m_peerTextures[q.peerKey];
        gpuTex.lastSeenFrame = m_rtFrameCounter;

        if (!gpuTex.tex || !gpuTex.srv)
        {
            D3D11_TEXTURE2D_DESC td = {};
            td.Width = Coop3dNametagRaster::kNametagTexWidth;
            td.Height = Coop3dNametagRaster::kNametagTexHeight;
            td.MipLevels = 1;
            td.ArraySize = 1;
            td.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
            td.SampleDesc.Count = 1;
            td.Usage = D3D11_USAGE_DEFAULT;
            td.BindFlags = D3D11_BIND_SHADER_RESOURCE;

            D3D11_SUBRESOURCE_DATA initData = {};
            D3D11_SUBRESOURCE_DATA* pInit = nullptr;
            if (q.rgbaPixels && q.rgbaPixels->size() == static_cast<size_t>(td.Width) * static_cast<size_t>(td.Height) * 4u)
            {
                initData.pSysMem = q.rgbaPixels->data();
                initData.SysMemPitch = td.Width * 4u;
                pInit = &initData;
            }
            if (FAILED(device->CreateTexture2D(&td, pInit, &gpuTex.tex)) || !gpuTex.tex)
                continue;
            if (FAILED(device->CreateShaderResourceView(gpuTex.tex, nullptr, &gpuTex.srv)) || !gpuTex.srv)
            {
                SafeRelease(gpuTex.tex);
                continue;
            }
            if (pInit)
                gpuTex.contentKey = q.contentKey;
        }
        else if (q.rgbaPixels && q.contentKey != gpuTex.contentKey &&
            q.rgbaPixels->size() == static_cast<size_t>(Coop3dNametagRaster::kNametagTexWidth) * static_cast<size_t>(Coop3dNametagRaster::kNametagTexHeight) * 4u)
        {
            ctx->UpdateSubresource(
                gpuTex.tex,
                0,
                nullptr,
                q.rgbaPixels->data(),
                Coop3dNametagRaster::kNametagTexWidth * 4u,
                0);
            gpuTex.contentKey = q.contentKey;
        }

        // Upload 2 triangles (TL, TR, BR) and (TL, BR, BL)
        D3D11_MAPPED_SUBRESOURCE mappedVb = {};
        if (SUCCEEDED(ctx->Map(m_vb, 0, D3D11_MAP_WRITE_DISCARD, 0, &mappedVb)))
        {
            auto* dst = static_cast<Vertex*>(mappedVb.pData);
            dst[0] = q.v[0];
            dst[1] = q.v[1];
            dst[2] = q.v[2];
            dst[3] = q.v[0];
            dst[4] = q.v[2];
            dst[5] = q.v[3];
            ctx->Unmap(m_vb, 0);
        }
        else
        {
            continue;
        }

        D3D11_MAPPED_SUBRESOURCE mappedCb = {};
        if (SUCCEEDED(ctx->Map(m_cb, 0, D3D11_MAP_WRITE_DISCARD, 0, &mappedCb)))
        {
            auto* cb = static_cast<NametagCB*>(mappedCb.pData);
            std::memcpy(cb->viewMatrix, activeView, sizeof(cb->viewMatrix));
            std::memcpy(cb->projMatrix, activeProj, sizeof(cb->projMatrix));
            cb->params[0] = activeFarPlane;
            cb->params[1] = std::clamp(q.alpha, 0.0f, 1.0f);
            cb->params[2] = zSrv ? 1.0f : 0.0f;
            cb->params[3] = 0.03f; // 3 cm bias in meters
            cb->screenParams[0] = 1.0f / static_cast<float>(bbW);
            cb->screenParams[1] = 1.0f / static_cast<float>(bbH);
            cb->screenParams[2] = q.downed ? 1.0f : 0.0f;
            cb->screenParams[3] = 0.0f;
            ctx->Unmap(m_cb, 0);
        }
        else
        {
            continue;
        }

        ctx->VSSetConstantBuffers(0, 1, &m_cb);
        ctx->PSSetConstantBuffers(0, 1, &m_cb);
        ctx->PSSetShaderResources(0, 1, &gpuTex.srv);
        ctx->Draw(6, 0);
        ++drawn;
    }

    m_rtDrawnQuads.store(drawn, std::memory_order_relaxed);

    // Evict stale peer GPU textures
    for (auto it = m_peerTextures.begin(); it != m_peerTextures.end();)
    {
        if (m_rtFrameCounter > it->second.lastSeenFrame + kPeerTextureEvictFrames)
        {
            SafeRelease(it->second.srv);
            SafeRelease(it->second.tex);
            it = m_peerTextures.erase(it);
        }
        else
        {
            ++it;
        }
    }
}

std::string Coop3dNametagRenderer::GetStatsSummary() const
{
    std::string err;
    {
        std::lock_guard<std::mutex> lock(m_errMutex);
        err = m_lastError;
    }
    std::ostringstream oss;
    oss << "rtCalls=" << m_rtCalls.load(std::memory_order_relaxed)
        << " rtDrawn=" << m_rtDrawnQuads.load(std::memory_order_relaxed)
        << " shaderOk=" << (m_shaderOk ? 1 : 0)
        << " useRtCam=" << m_useRtCam.load(std::memory_order_relaxed)
        << " hasZTarget=" << m_hasZTarget.load(std::memory_order_relaxed)
        << " zTarget=" << m_zW.load(std::memory_order_relaxed) << "x" << m_zH.load(std::memory_order_relaxed)
        << " bb=" << m_bbW.load(std::memory_order_relaxed) << "x" << m_bbH.load(std::memory_order_relaxed)
        << " zFmt=" << m_probeZFmt.load(std::memory_order_relaxed)
        << std::fixed << std::setprecision(5)
        << " far=" << std::setprecision(1) << m_probeFarPlane.load(std::memory_order_relaxed)
        << std::setprecision(5)
        << " zCenter=" << m_probeZCenter.load(std::memory_order_relaxed)
        << " zQuad=" << m_probeZQuad.load(std::memory_order_relaxed)
        << std::setprecision(2)
        << " quadDepthM=" << m_probeQuadDepthMeters.load(std::memory_order_relaxed)
        << " quadUv=" << m_probeQuadUvX.load(std::memory_order_relaxed) << "," << m_probeQuadUvY.load(std::memory_order_relaxed)
        << " lastError=" << err;
    return oss.str();
}
