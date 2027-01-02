using System.Net;
using System.Net.Sockets;
using System.Text;

namespace SilverPalace.SessionHost;

/// <summary>
/// 本地控制端口（只监听 127.0.0.1）：一行一条文本命令，回一行 JSON。每个连接单独一个线程，
/// 这样耗时的 launch / disconnect 不会挡住 status。
/// 命令：status | preview on|off | hide | readonly on|off | topmost on|off | bounds x,y,w,h
///       connect | disconnect | launch &lt;base64(JSON)&gt; | quit
/// </summary>
internal sealed class HostServer : IDisposable
{
    private readonly TcpListener _listener;
    private readonly HostForm _form;
    private volatile bool _stopped;
    private readonly Thread _thread;

    public HostServer(HostForm form, int port)
    {
        _form = form;
        _listener = new TcpListener(IPAddress.Loopback, port);
        _listener.Start();
        _thread = new Thread(Loop) { IsBackground = true, Name = "SpHostControl" };
        _thread.Start();
    }

    private void Loop()
    {
        while (!_stopped)
        {
            try
            {
                var client = _listener.AcceptTcpClient();
                var t = new Thread(() => HandleClient(client)) { IsBackground = true, Name = "SpHostClient" };
                t.Start();
            }
            catch (SocketException)
            {
                if (_stopped) break;
            }
            catch (ObjectDisposedException)
            {
                break;
            }
            catch (Exception ex)
            {
                try { HostLog.Write("控制端口异常: " + ex.Message); } catch { }
            }
        }
    }

    private void HandleClient(TcpClient client)
    {
        try
        {
            using (client)
            {
                client.ReceiveTimeout = 5000;
                client.SendTimeout = 10000;
                using var stream = client.GetStream();
                using var reader = new StreamReader(stream, Encoding.UTF8, false, 1024, leaveOpen: true);
                using var writer = new StreamWriter(stream, new UTF8Encoding(false), 1024, leaveOpen: true) { AutoFlush = true, NewLine = "\n" };
                var line = reader.ReadLine();
                if (line == null) return;
                var reply = _form.HandleCommandFromServer(line.Trim());
                writer.WriteLine(reply);
            }
        }
        catch (Exception ex)
        {
            try { HostLog.Write("控制连接异常: " + ex.Message); } catch { }
        }
    }

    public void Dispose()
    {
        _stopped = true;
        try { _listener.Stop(); } catch { }
    }
}