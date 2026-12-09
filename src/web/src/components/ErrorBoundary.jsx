import { Component } from 'react';

/**
 * Si una pantalla falla al pintarse (o no se puede descargar su fichero tras publicar una versión nueva),
 * se muestra un aviso con «Reintentar» en lugar de dejar la página en blanco.
 */
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error('[CineStart] Error al pintar la pantalla:', error, info?.componentStack);
  }

  componentDidUpdate(prev) {
    // al cambiar de ruta se limpia el error para que la nueva pantalla pueda pintarse
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });
  }

  render() {
    if (!this.state.error) return this.props.children;
    const chunk = /dynamically imported module|Loading chunk|Failed to fetch/i.test(String(this.state.error?.message));
    return (
      <div className="page container notfound" role="alert">
        <h1 className="page-title">Algo ha fallado</h1>
        <p className="muted">
          {chunk
            ? 'Hay una versión nueva de CineStart. Recarga la página para seguir.'
            : 'No hemos podido mostrar esta pantalla. Prueba otra vez; si sigue pasando, vuelve a la portada.'}
        </p>
        <div style={{ display: 'flex', gap: '0.75rem', justifyContent: 'center', flexWrap: 'wrap' }}>
          <button type="button" className="btn btn--primary" onClick={() => window.location.reload()}>
            Reintentar
          </button>
          <a href="/" className="btn btn--ghost">
            Volver a Descubrir
          </a>
        </div>
      </div>
    );
  }
}
