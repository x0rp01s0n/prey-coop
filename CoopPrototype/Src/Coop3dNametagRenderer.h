#pragma once

#include <atomic>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

struct ID3D11Buffer;
struct ID3D11BlendState;
struct ID3D11DepthStencilState;
struct ID3D11InputLayout;
struct ID3D11PixelShader;
struct ID3D11RasterizerState;
struct ID3D11SamplerState;
struct ID3D11ShaderResourceView;
struct ID3D11Texture2D;
struct ID3D11VertexShader;

class Coop3dNametagRenderer
{
public:
    struct Vertex
    {
        float x = 0.0f;
        float y = 0.0f;
        float z = 0.0f;
        float u = 0.0f;
        float v = 0.0f;
    };

    struct BillboardQuadDraw
    {
        uint64_t peerKey = 0;
        Vertex v[4]{}; // TL(0,0), TR(1,0), BR(1,1), BL(0,1)
        float alpha = 1.0f;
        bool downed = false;
        uint64_t contentKey = 0;
        std::shared_ptr<std::vector<uint8_t>> rgbaPixels; // set only when contentKey changed
    };

    struct FrameSnapshot
    {
        float viewMatrix[16]{};
        float projMatrix[16]{};
        float farPlane = 1000.0f;
        bool valid = false;
        std::vector<BillboardQuadDraw> quads; // sorted back-to-front
    };

    Coop3dNametagRenderer() = default;
    ~Coop3dNametagRenderer();

    Coop3dNametagRenderer(const Coop3dNametagRenderer&) = delete;
    Coop3dNametagRenderer& operator=(const Coop3dNametagRenderer&) = delete;

    void PublishFrame(FrameSnapshot snapshot);
    void ClearFrame();
    void RequestDepthProbe();

    void RenderOnRenderThread();
    void ShutdownOnRenderThread();

    std::string GetStatsSummary() const;

private:
    struct PeerGpuTexture
    {
        ID3D11Texture2D* tex = nullptr;
        ID3D11ShaderResourceView* srv = nullptr;
        uint64_t contentKey = 0;
        uint64_t lastSeenFrame = 0;
    };

    bool EnsurePipelineResources(void* d3dDevicePtr);
    void ReleasePipelineResources();

    std::mutex m_frameMutex;
    FrameSnapshot m_pendingFrame;

    // Render-thread-only D3D11 objects
    bool m_initAttempted = false;
    bool m_shaderOk = false;
    ID3D11VertexShader* m_vs = nullptr;
    ID3D11PixelShader* m_ps = nullptr;
    ID3D11InputLayout* m_inputLayout = nullptr;
    ID3D11Buffer* m_vb = nullptr;
    ID3D11Buffer* m_cb = nullptr;
    ID3D11BlendState* m_blendState = nullptr;
    ID3D11RasterizerState* m_rasterState = nullptr;
    ID3D11DepthStencilState* m_depthState = nullptr;
    ID3D11SamplerState* m_sampler = nullptr;
    std::unordered_map<uint64_t, PeerGpuTexture> m_peerTextures;
    uint64_t m_rtFrameCounter = 0;

    // Diagnostic stats (updated on render thread, read from main thread probe)
    std::atomic<uint64_t> m_rtCalls{0};
    std::atomic<uint32_t> m_rtDrawnQuads{0};
    std::atomic<uint32_t> m_hasZTarget{0};
    std::atomic<uint32_t> m_bbW{0};
    std::atomic<uint32_t> m_bbH{0};
    std::atomic<uint32_t> m_zW{0};
    std::atomic<uint32_t> m_zH{0};
    std::atomic<uint32_t> m_useRtCam{0};
    std::atomic<bool> m_depthProbeRequested{false};
    std::atomic<float> m_probeFarPlane{0.0f};
    std::atomic<float> m_probeZCenter{-1.0f};
    std::atomic<float> m_probeZQuad{-1.0f};
    std::atomic<float> m_probeQuadDepthMeters{-1.0f};
    std::atomic<float> m_probeQuadUvX{-1.0f};
    std::atomic<float> m_probeQuadUvY{-1.0f};
    std::atomic<uint32_t> m_probeZFmt{0};
    mutable std::mutex m_errMutex;
    std::string m_lastError = "none";
};
