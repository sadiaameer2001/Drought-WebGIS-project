<?xml version="1.0" encoding="UTF-8"?>
<StyledLayerDescriptor version="1.0.0"
  xmlns="http://www.opengis.net/sld" xmlns:ogc="http://www.opengis.net/ogc"
  xmlns:xlink="http://www.w3.org/1999/xlink"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xsi:schemaLocation="http://www.opengis.net/sld http://schemas.opengis.net/sld/1.0.0/StyledLayerDescriptor.xsd">
  <NamedLayer>
    <Name>drought_class</Name>
    <UserStyle>
      <Title>KhushkSali - drought class</Title>
      <FeatureTypeStyle>

        <Rule>
          <Title>No drought</Title>
          <ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>drought_class</ogc:PropertyName><ogc:Literal>No drought</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>
          <PolygonSymbolizer>
            <Fill><CssParameter name="fill">#edf8e9</CssParameter></Fill>
            <Stroke><CssParameter name="stroke">#9e9e9e</CssParameter><CssParameter name="stroke-width">0.4</CssParameter></Stroke>
          </PolygonSymbolizer>
        </Rule>

        <Rule>
          <Title>Mild</Title>
          <ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>drought_class</ogc:PropertyName><ogc:Literal>Mild</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>
          <PolygonSymbolizer>
            <Fill><CssParameter name="fill">#fee391</CssParameter></Fill>
            <Stroke><CssParameter name="stroke">#9e9e9e</CssParameter><CssParameter name="stroke-width">0.4</CssParameter></Stroke>
          </PolygonSymbolizer>
        </Rule>

        <Rule>
          <Title>Moderate</Title>
          <ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>drought_class</ogc:PropertyName><ogc:Literal>Moderate</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>
          <PolygonSymbolizer>
            <Fill><CssParameter name="fill">#fe9929</CssParameter></Fill>
            <Stroke><CssParameter name="stroke">#9e9e9e</CssParameter><CssParameter name="stroke-width">0.4</CssParameter></Stroke>
          </PolygonSymbolizer>
        </Rule>

        <Rule>
          <Title>Severe</Title>
          <ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>drought_class</ogc:PropertyName><ogc:Literal>Severe</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>
          <PolygonSymbolizer>
            <Fill><CssParameter name="fill">#d95f0e</CssParameter></Fill>
            <Stroke><CssParameter name="stroke">#9e9e9e</CssParameter><CssParameter name="stroke-width">0.4</CssParameter></Stroke>
          </PolygonSymbolizer>
        </Rule>

        <Rule>
          <Title>Extreme</Title>
          <ogc:Filter><ogc:PropertyIsEqualTo><ogc:PropertyName>drought_class</ogc:PropertyName><ogc:Literal>Extreme</ogc:Literal></ogc:PropertyIsEqualTo></ogc:Filter>
          <PolygonSymbolizer>
            <Fill><CssParameter name="fill">#8c2d04</CssParameter></Fill>
            <Stroke><CssParameter name="stroke">#9e9e9e</CssParameter><CssParameter name="stroke-width">0.4</CssParameter></Stroke>
          </PolygonSymbolizer>
        </Rule>

      </FeatureTypeStyle>
    </UserStyle>
  </NamedLayer>
</StyledLayerDescriptor>
